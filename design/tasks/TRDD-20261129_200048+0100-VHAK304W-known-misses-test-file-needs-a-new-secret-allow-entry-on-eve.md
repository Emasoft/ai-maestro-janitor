---
trdd-id: VHAK304W
title: known-misses test file needs a new secret-allow entry on every edit because one cookie fixture gives a finding with no line
column: backburner
status: tasked
created: 2026-11-29T20:00:48+0100
updated: 2026-12-26T21:20:07+0100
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
approval-datetime: 2026-11-29T20:00:48+0100
relevant-rules: [28]
---

# known-misses test file needs a new secret-allow entry on every edit because one cookie fixture gives a finding with no line

Found 2026-11-29 while committing the TRDD-9RCOIION DEFECT tests. The commit secret scan flags hooks/secret-shield/tests/known-misses.test.ts with [gitlab-session-cookie] at line ?, a finding it reports with no line number (why is not yet known: a match spanning several lines, a multi-line template literal, or the engine line mapper), so only a blob: entry in .janitor-secret-allow can exempt it, and a blob: entry covers one exact file version. Four versions now carry their own entry (00d35e4f, bb8e6a1c, 8f7b8b6c, a2c2ebcf). Verified: the HEAD content plus one blank line, staged in a scratch index, prints the same single REVIEW-ME entry, so the hit is in content already at HEAD, not in new text. Inferred, not located: likely one of the in-code gitlab session fixtures (around lines 373-404). Fix: first locate the hit (bisect the file in a scratch index until the entry disappears); then either make staged_secret_scan.py report a line for a spanning match, so a line: entry works for every file, or build the fixture _gitlab_session name at runtime with the file's j() helper (or devitalize it otherwise), so the commit scan no longer flags the file; keep the old blob entries, since push and publish scans of a commit range read the allow list from the tip and may meet the older blobs.

## Approval log

- 2026-11-29T20:00:48+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
2026-12-26, main-agent@ai-maestro-janitor: copied from the unmerged branch fix/issues-380-388. .janitor-secret-allow on the current branch still holds three blob entries for that test file, so the finding still stands.
