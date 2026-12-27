---
trdd-id: ZTNYD0Q1
title: design-tracked autofix stages untracked cards so an unrelated by-name commit sweeps them in
column: complete
status: archived
created: 2026-11-26T21:14:57+0100
updated: 2026-12-27T15:55:56+0100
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
approval-datetime: 2026-11-26T21:14:57+0100
---

# design-tracked autofix stages untracked cards so an unrelated by-name commit sweeps them in

Observed 2026-11-26: scripts/detectors/design-tracked.py _warn_untracked (lines 153-197) runs git add on every design card untracked for over 24 h when autofix is on. git commit takes the whole index, so the next by-name commit of an unrelated file carried the staged card ADIFHEC5 into commit 53133f07, a card whose write-once created-by field falsely named the user. The agent's by-name git add did not protect against it; only checking git diff --cached --stat before the commit would have.

Fix: never stage. Report the untracked cards (as the autofix-off branch already does) and leave the commit decision to the agent who owns them. An untracked card may be unreviewed, private or wrong, and staging it hands a decision the detector cannot make to whatever commit comes next.

## Acceptance
- [x] _warn_untracked no longer runs git add in either autofix mode
- [x] a test pins that an untracked old card is reported and the index is unchanged
- [x] the detector roster memory page is updated: the roster list says it only names old untracked cards, and ATOM-RDMJ-6Y4E, which still said it runs git add, is corrected with a lesson (2026-12-27)

## Approval log

- 2026-11-26T21:14:57+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
2026-12-26, main-agent@ai-maestro-janitor: TRDD-O26M70FZ asked the owner whether the janitor may stage new cards in every project. I closed it with reference to this card, but this card does not name propose(): applying its reason there is my conclusion, not a decision of the owner. The owner was asked to confirm it; if they decide otherwise, a new card is needed.
- 2026-12-27T15:55:56+0100 — COMPLETE by main-agent@ai-maestro-janitor. eb43ba2ff is in v3.13.4; the memory page that said the opposite is corrected.
