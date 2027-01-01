---
trdd-id: MGP0P32C
title: privacy scan reads an all-digit short commit SHA in a TRDD card as a US social security number
column: backburner
status: tasked
created: 2026-11-29T20:08:30+0100
updated: 2026-12-26T21:20:09+0100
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
approval-datetime: 2026-11-29T20:08:30+0100
---

# privacy scan reads an all-digit short commit SHA in a TRDD card as a US social security number

Found 2026-11-29: committing a card whose implementation-commits list held a 9-character short commit id made only of digits was blocked by the pre-commit privacy scan with [pii-us_ssn] on that line. The id was the short form of a real commit of this repository (a 12-character prefix of the same commit contains letters and passes). Worked around with a longer prefix that contains a letter. Fix: suppress pii-us_ssn for a 9-digit run only when it resolves to a reachable commit of the repository (git cat-file -e <run>^{commit}); a field name such as implementation-commits: is never enough on its own, since anything can be written into a field. Tests: an all-digit short id that resolves to a commit passes, and a 9-digit value that does not resolve to a commit is still flagged. Open question for the builder: whether a plain 9-digit run with no separators should stay an SSN signal at all (a rule change that affects every file).

## Approval log

- 2026-11-29T20:08:30+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
2026-12-26, main-agent@ai-maestro-janitor: copied from the unmerged branch fix/issues-380-388. The check still blocks nine-digit numbers in cards; it was met again in December 2026.
