---
trdd-id: 3CH79D4P
title: What issue 354 still asks for after the environment dump guard
column: backburner
status: tasked
created: 2026-12-27T11:36:22+0100
updated: 2026-12-27T11:42:48+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: security
min-approval-requirement: none
scope: project
project-id: ai-maestro-janitor
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-12-27T11:36:22+0100
npt: []
---

# What issue 354 still asks for after the environment dump guard

Emasoft/ai-maestro-janitor#354 stays open for the parts that TRDD-G14LKPEC left out on 2026-11-15. This card keeps them together so that the issue has an owner on the board.

- Redact a leaked value in place, in the file where it was found. Today the detector env-secret-on-disk only reports.
- A faster search for many values at once in Rust (Aho-Corasick). Measure first: the passes of today are cut by their time limits, see TRDD-ZANQ1QW0 and TRDD-GX6HUNGB.
- Let the secret shield take the live values of the session as search terms. It needs the shield to be wired in (TRDD-2V7OAUPE).
- Moving the extra name words into the shield is TRDD-Q6LPJTPO, not this card.
- Not to be worked: the saved logins as search terms, because the owner stopped all work on the OAuth rotator on 2026-11-05.

## Acceptance
- [ ] A found value can be redacted in place on request, only in files the janitor may change, with a way back that does not leave the value readable on disk, and the change shown without the value.
- [ ] The search speed is measured before and after, and the Rust search is built only if the measurement calls for it.
- [ ] A value of the session's environment is masked by the shield even when no pattern matches it.
- [ ] Every new test fails when its check is taken out.
- [ ] Issue 354 is answered with what is done and what is not.

## Approval log

- 2026-12-27T11:36:22+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.

## Notes

2026-12-27, main-agent@ai-maestro-janitor: coverage is part of this. The pass of 2026-12-26 11:02 read 59 files, left 52195 for the next one and cut its listing after 30 s; it is the last line in the log seen on 2026-12-27, although the detector is set to run hourly. The heartbeat was skipped on this host in that time because the CPU was over the limit.
