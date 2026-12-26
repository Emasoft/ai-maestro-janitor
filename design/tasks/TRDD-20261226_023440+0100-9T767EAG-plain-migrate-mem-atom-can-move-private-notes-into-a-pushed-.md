---
trdd-id: 9T767EAG
title: Plain migrate-mem-atom can move private notes into a pushed project page
column: todo
status: tasked
created: 2026-12-26T02:34:40+0100
updated: 2026-12-26T02:34:40+0100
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
approval-datetime: 2026-12-26T02:34:40+0100
---

# Plain migrate-mem-atom can move private notes into a pushed project page

## Problem

Found while closing GitHub issue 436 (card TRDD-IWZ6SJ08), by reading the code, not by running it:

- Plain `memgrep migrate-mem-atom` (without `--leave-link`) can move the text of a USER or LOCAL atom into a PROJECT page. The only scope check in `cmd_migrate_cli` sits under `if a.leave_link`. A PROJECT page is tracked and pushed, so private text can reach GitHub. This is already so in v3.13.4.
- `split-mem-topic --into` with a target that does not exist yet passes the scope guard when its raw path holds no scope name (the guard's documented "Known ceiling"). Inferred, not run.

## Wanted

- `migrate-mem-atom` refuses to move text from LOCAL or USER down into PROJECT, before anything is written. Moving within one scope, and up from PROJECT, keeps working.
- The scope of a split target that does not exist yet is taken from its resolved parent folder.

## Acceptance

- [ ] migrate from USER to PROJECT and from LOCAL to PROJECT refuses, both files byte-identical, with a test that fails without the check
- [ ] migrate inside one scope and from PROJECT to USER still works, with a test
- [ ] split into a new page in a wider-read scope refuses, with a test that fails without the change
- [ ] the spec wikimem-memgrep-spec names the rule

## Approval log

- 2026-12-26T02:34:40+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
