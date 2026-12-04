---
trdd-id: MEF7A6JS
title: memgrep migrate-mem-atom accepts a lesson id and builds a write that drops lessons of the destination page
column: todo
status: tasked
created: 2026-12-04T06:59:51+0100
updated: 2026-12-04T07:14:36+0100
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
approval-datetime: 2026-12-04T06:59:51+0100
parent-trdd: 2LQSWNHW
---

# memgrep migrate-mem-atom accepts a lesson id and builds a write that drops lessons of the destination page

Found 2026-12-04 by the main agent while deciding TRDD-2LQSWNHW. On scratch copies of the PROJECT pages janitor-has-no-off-switch-but-disarm (source) and janitor-fleet-control-plane (destination): memgrep migrate-mem-atom ATOM-NOSW-9RMV (a page-level lesson id, footnote 2 of the source) exits 1 with: write gate refused (id-set rule; nothing was written; 2 violation(s)), naming ATOM-QK7M-0001 and ATOM-QK7M-0003, two ids of the DESTINATION page. Same result with installed memgrep 0.3.0 (e92f82c) and with the clean build 0.3.0 (f3fa742). Control on the same copies: migrate-mem-atom ZMK6TA6B (a real atom of the source) exits 0 and reports migrated, 0 footnotes moved. So the verb does not reject a lesson id; it plans a move whose result loses two destination lessons, and only the id-set gate stops it. Nothing was written in any run. Expected: the verb rejects an id that names a lesson with a message that says so and names the remedy, before it plans a write. Not checked: which code path resolves the id and why the plan drops ATOM-QK7M-0001 and 0003 but not 0002; whether the same happens with other verbs that take an atom id. Acceptance: a test where a lesson id is passed to migrate-mem-atom and the verb exits non-zero with the clear message, both pages byte-identical; the control move still passes.

## Approval log

- 2026-12-04T06:59:51+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.

## State

- 2026-12-04T07:14:35+0100 Test limits: the lesson-id run was not made on HEAD source (after 956309d6); it ran on installed e92f82c and clean build f3fa742. The control run (a real atom id, exit 0) ran only on the installed binary.
