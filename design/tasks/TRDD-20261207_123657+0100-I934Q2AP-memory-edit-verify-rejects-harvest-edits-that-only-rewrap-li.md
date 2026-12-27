---
trdd-id: I934Q2AP
title: memory edit verify rejects harvest edits that only rewrap lines
column: backburner
status: tasked
created: 2026-12-07T12:36:57+0100
updated: 2026-12-27T15:14:38+0100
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
approval-datetime: 2026-12-07T12:36:57+0100
pre-block-column: todo
unblock-when: [date:>=2027-01-26]
review-after: 2027-01-26
---

# memory edit verify rejects harvest edits that only rewrap lines

GitHub issue Emasoft/ai-maestro-janitor#403. Card minted by the main agent from the issue triage of 2026-12-07 (reports/sonnet-worker/20261207_100047+0100-issue-triage.md).

Fix line: scripts/lib/memory_edit_verify.py:364-376 _substantive_body_lines and :591-619 mirror_preservation_ok: normalize wrapping; harvest needs an in-place verb or a distinct mirror name. Nearest TRDD-4G1RJWKK.

## Acceptance
- [ ] the fix lands with a regression test
- [ ] the issue is closed after the release that ships it

## Approval log

- 2026-12-07T12:36:57+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-26T07:41:36+0100 — column → blocked by main-agent@ai-maestro-janitor. waits for a live event, see Parked 2026-12-26; re-check 2027-01-26
- 2026-12-27T15:14:38+0100 — column → backburner by main-agent@ai-maestro-janitor. waits for a date and a live event, not for a blocker; see Parked 2026-12-26, look again on 2027-01-26

## Parked 2026-12-26

No work is left here; one real event is missing: A harvest on janitor 3.13.4 or later meets a raw note whose own name is taken, creates the page under another slug and stamps the watermark; then close #403. Check with: find <project>/reports_dev/janitor-memory-subconscious-agent -name '*harvest*' -newermt 2026-12-23, and read the report. Harvest dispatches ran here on 12-24 and 12-25, but no such report was found under this repo. Look again on 2027-01-26, or earlier when the event is seen.
