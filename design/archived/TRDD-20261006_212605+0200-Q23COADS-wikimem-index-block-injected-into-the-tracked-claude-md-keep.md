---
trdd-id: Q23COADS
title: Wikimem index block injected into the tracked CLAUDE.md keeps the file permanently dirty
column: complete
status: archived
created: 2026-10-06T21:26:05+0200
updated: 2026-12-25T00:00:07+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: bugfix
min-approval-requirement: none
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-10-06T21:26:05+0200
implementation-commits: [980c3891]
---

# Wikimem index block injected into the tracked CLAUDE.md keeps the file permanently dirty

## ⏵ STATE — READ THIS FIRST ON RESUME (authoritative; supersedes the body) — 2026-10-06

Shipped in v3.8.0 (980c3891 pins byte-identical consecutive runs of the index block); GitHub issue #328 left open, comment https://github.com/Emasoft/ai-maestro-janitor/issues/328#issuecomment-6025980705.
NEXT ACTION: wait for the owner's decision on whether a generated index block belongs in CLAUDE.md; close #328 and move this card to complete only after that decision.
Issue left open for the owner's decision on whether a generated index block belongs in CLAUDE.md; the card stays in testing.

Source: GitHub issue Emasoft/ai-maestro-janitor#328 (opened 2026-10-03). Part of the issue sweep TRDD-FQVEILVK. Symptom, in plain words: The session start hook writes an auto-generated index block with a fresh timestamp into the tracked CLAUDE.md, so it always shows as modified and a by-name add sweeps the block into a commit. Acceptance: the symptom is gone in a test that failed before the fix, or the issue is shown obsolete or already fixed with evidence; a closing comment on the issue names the commit and the release.
2026-10-07: the owner decision on #328 now lives on proposal TRDD-Q9MU9CWK (three options); this card waits on it.
2026-11-16: janitor#328 step 1 done in 52a90b81: the CLAUDE.md wikimem index lists root topics only (9 lines), written by the installed 3.9.3 index script; a second run reported it already current and the check reported it conforming and fresh. Step 2 still open: add a page under an existing topic, rerun the index, and confirm CLAUDE.md stays clean in a fresh session.

## Approval log

- 2026-10-06T21:26:05+0200 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-10-06T22:08:22+0200 — column → testing by main-agent@ai-maestro-janitor.
2026-10-09 STAYS in testing (board drain, wave 3): the code part is released and tests/test_claudemd_slim.py passes (21), but the card waits on the decision recorded on proposal TRDD-Q9MU9CWK (whether a generated index block belongs in CLAUDE.md), and issue 328 is open for it. Not yet taken up by the drain. Assessment: reports/board/20261009_231333+0200-wave3-batchB.md.
2026-10-10 STAYS in testing (drain rule 4): waits on the owner's answer on option (b) of proposal TRDD-Q9MU9CWK, asked on 2026-10-10; the main session does not decide it.
- 2026-12-24, main agent, checked by me: the owner's choice is on the archived TRDD-Q9MU9CWK and issue 328 is closed since 2026-11-16. Step 2: 14 commits changed the project memory since 2026-11-16, and CLAUDE.md was neither changed nor left dirty.
- 2026-12-25T00:00:07+0100 — COMPLETE by main-agent@ai-maestro-janitor. field check seen.

## Acceptance

- [x] The owner has decided whether a generated index block belongs in CLAUDE.md, and issue 328 is closed. (list written 2026-12-24 from the text of this card; the evidence is in the Approval log)
- [x] Changes to the project memory leave CLAUDE.md clean.
