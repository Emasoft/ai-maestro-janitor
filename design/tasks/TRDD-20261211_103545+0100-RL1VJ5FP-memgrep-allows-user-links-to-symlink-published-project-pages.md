---
trdd-id: RL1VJ5FP
title: memgrep allows USER links to symlink-published PROJECT pages and the spec allows naming a private note in plain text
column: todo
status: tasked
created: 2026-12-11T10:35:45+0100
updated: 2026-12-11T10:35:45+0100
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
approval-datetime: 2026-12-11T10:35:45+0100
---

# memgrep allows USER links to symlink-published PROJECT pages and the spec allows naming a private note in plain text

## Owner rules 2026-12-11 (verbatim)

"in the wikimem privacy is regulated in accord with the scope. user scoped wikipages cannot link local scoped wikipages or project scoped wikipages (unless they are published as user scoped with the symlink). projec scoped wikipages can link to user scoped pages, but cannot link to local scoped pages. and local scoped pages can link to everything, both user and project scoped."

"yes, an user wikimem page can contain any content unless it is about undisclosed informations about the project or the user local machine."

## Work

1. GitHub issue 436: installed memgrep (e92f82c) reports link-downward-cross-scope for a USER page linking to a symlink-published PROJECT page. Reproducer in the issue. Check the unreleased source too.
2. Spec WM-LINT-05 says "never publish the name" for a LOCAL target from USER. Align it with the second owner rule: a plain-text mention from a USER page is allowed unless it discloses private information. The link stays forbidden.

## Approval log

- 2026-12-11T10:35:45+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
