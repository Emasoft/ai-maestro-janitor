---
trdd-id: DCI0BG66
title: prrdgrep show fails for a bare rule number such as 33 although 33.1 and G33.1 work
column: backburner
status: tasked
created: 2026-11-19T12:34:09+0100
updated: 2026-12-27T15:14:34+0100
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
approval-datetime: 2026-11-19T12:34:09+0100
relevant-rules: [34]
pre-block-column: todo
unblock-when: [date:>=2027-01-26]
review-after: 2027-01-26
---

# prrdgrep show fails for a bare rule number such as 33 although 33.1 and G33.1 work

## Symptom (by the orchestrator, 2026-11-19, unverified unless stated)

- prrdgrep show 33 fails with: no PRRD record "33". show 33.1 and show G33.1 work.
- The PRRD design rule says tools must accept the number alone and ignore any G/S letter.
- The tool is not janitor code: ~/.local/bin/prrdgrep is a launcher that dispatches to the ai-maestro install (hypothesis, not verified: the implementation is under lib/pillar/ of the ai-maestro project, https://github.com/Emasoft/ai-maestro; upstream of the fork is 23blocks-OS/ai-maestro). Nothing is posted anywhere; the owner decides whether to file an issue there (the rule git-and-destructive-safety applies).

## Governing

PRRD G34.1.

## Done means

- [ ] Reproduced or shown absent, then filed with the ai-maestro project (owner decision) and a janitor-side note until fixed.

## Approval log

- 2026-11-19T12:34:09+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-26T07:39:17+0100 — column → blocked by main-agent@ai-maestro-janitor. waits for a live event, see Parked 2026-12-26; re-check 2027-01-26
- 2026-12-27T15:14:34+0100 — column → backburner by main-agent@ai-maestro-janitor. waits for a date and a live event, not for a blocker; see Parked 2026-12-26, look again on 2027-01-26

## Parked 2026-12-26

No work is left here; one real event is missing: The `prrdgrep` on PATH resolves a bare number: `prrdgrep --design-dir <project>/design show 34` exits 0 (needs the PATH launcher replaced by the 3-pillars one, or the fix ported to ai-maestro). Look again on 2027-01-26, or earlier when the event is seen.
