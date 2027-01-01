---
trdd-id: ROG60LFB
title: Tests must not see the API keys of the machine
column: todo
status: tasked
created: 2026-12-25T03:02:34+0100
updated: 2026-12-26T19:32:54+0100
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
approval-datetime: 2026-12-25T03:02:34+0100
---

# Tests must not see the API keys of the machine

On 2026-12-25 a failing test of tests/test_nudge_snapshot.py printed its fixture, a copy of the whole environment, and a live API key landed in a local test log. That helper is fixed (755b5d1ad). A search counts 100 test files that copy the environment in some form.

Fix once for all: tests/conftest.py drops every variable whose name marks a secret (scripts/lib/secret_names.py) before the first test module loads, as it already does for host plugin options.

## Acceptance
- [ ] A test proves that a made-up secret variable set before pytest starts is absent inside a test and in a child process
- [ ] Removing the scrub turns that test red
- [ ] Tests that set their own made-up secrets still pass

## Approval log

- 2026-12-25T03:02:34+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-25T09:28:55+0100 — column → dev by main-agent@ai-maestro-janitor.
- 2026-12-25T11:54:23+0100 — column → todo by main-agent@ai-maestro-janitor.

## State 2026-12-25

Not started. Starts after the release, because it changes the environment of every test.

## Two exceptions that the acceptance must name

The builder kept JANITOR_TEST_GH_TOKEN (one test reads it) and GIT_CONFIG_KEY_<n> (git settings, which can hold a credential inside a URL in rare setups). Both reach every test and child process. The code is on feat/issues-next-b, untested.
