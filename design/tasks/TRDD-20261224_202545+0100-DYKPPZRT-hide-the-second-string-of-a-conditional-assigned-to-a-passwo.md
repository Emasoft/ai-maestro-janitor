---
trdd-id: DYKPPZRT
title: Hide the second string of a conditional assigned to a password
column: todo
status: tasked
created: 2026-12-24T20:25:45+0100
updated: 2026-12-24T22:27:33+0100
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
approval-datetime: 2026-12-24T20:25:45+0100
---

# Hide the second string of a conditional assigned to a password

Found 2026-12-24 in the copy of the shield that the janitor ships, with made-up values through redact_texts: in password = ok ? "a" : "b" and token = c ? "aaa" : "abcde" the second string stays readable. A plain assignment is hidden.

Reported to the library as https://github.com/Emasoft/secrets-shield-core/issues/26, because the owner ordered one shared library (TRDD-RYFF7ZZR). Next step: read the answer there. If the library hides it, the adoption brings the fix and this card closes with a test on the adopted version. If the adoption is not close, add the rule and its tests to our copy.

Done when: both lines are hidden, and a conditional on result words such as pass and fail that is not assigned to a secret name behaves as before.


## Approval log

- 2026-12-24T20:25:45+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.

## Answer of the library

- 2026-12-24, issue 26: v0.4.0 and the current code both leave the second string visible, and also the default behind || and ?? (password = env.PW || a string). It is listed in KNOWN-MISSES for 0.5.0 and planned for 0.6.0. This card covers all three forms.
- 2026-12-24, later: the rule built for 0.6.0 hides the string behind || and ?? and in a conditional only when it has a digit, and letters of both cases or 16 characters. Strings without a digit stay visible, so this card is not closed by 0.6.0 as built. Reason given: of 160 such strings in real source files 3 had a digit, and many others were plain words. Whether all strings there must be hidden is the owner's decision.
