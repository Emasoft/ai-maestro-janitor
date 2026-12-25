---
trdd-id: 2MU62A5F
title: the resume shows the tool and event items Jev kept even on a thin session
column: superseded
status: archived
created: 2026-10-05T10:57:06+0200
updated: 2026-12-24T23:14:49+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: feature
min-approval-requirement: none
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-10-05T10:57:06+0200
parent-trdd: D7RLXAN1
implementation-commits: [09b769b2, 52c87cbb]
superseded-by: [5AFVXQKS]
---

# the resume shows the tool and event items Jev kept even on a thin session

Acceptance (c) of TRDD-D7RLXAN1 failed: on thin sessions 0 of 2 tool and event items Jev kept were shown after the resume.
Nothing is built for it yet; it changes the item rule of TRDD-U6C3YXEL, which is superseded, and TRDD-350W5II2 does not cover it.
Wanted: the resume injects the tool and event items Jev kept, not only the token stage's set, so a thin session still shows 3.

## Approval log

- 2026-10-05T10:57:06+0200 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-10-07T09:35:57+0200 — column → testing by main-agent@ai-maestro-janitor. built; the real-session re-render is still outstanding
2026-10-09 STAYS in testing (board drain, wave 3): its second acceptance box is open: the two real thin sessions named on TRDD-D7RLXAN1 must be re-rendered and show 3 kept items; that re-render sends real transcript text to the Jev provider and has not been run. Tests pass (tests/test_jev_compaction.py, 123). Assessment: reports/board/20261009_231529+0200-wave3-batchA.md.
- 2026-12-24, main agent: superseded by TRDD-5AFVXQKS. What was still open here is an observation of the janitor's own clear, compaction or handoff. That code was deleted on the owner's order of 2026-11-27 in a5bca9843, in v3.13.4 (checked: the files are gone), so it can no longer be seen. Closed as replaced, not as proven.
- 2026-12-24T23:14:49+0100 — SUPERSEDED by main-agent@ai-maestro-janitor. its code was removed by TRDD-5AFVXQKS.

## Acceptance

- [x] The resume injects the tool and event items Jev kept, not only the token stage's set (met by 09b769b2 and 52c87cbb; four tests in tests/test_jev_compaction.py).
- [ ] The two real thin sessions named in the card are re-rendered and show 3 items (NOT done).
