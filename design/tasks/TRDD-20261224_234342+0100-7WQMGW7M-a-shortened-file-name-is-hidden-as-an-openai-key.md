---
trdd-id: 7WQMGW7M
title: A shortened file name is hidden as an OpenAI key
column: todo
status: tasked
created: 2026-12-24T23:43:42+0100
updated: 2026-12-24T23:43:42+0100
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
approval-datetime: 2026-12-24T23:43:42+0100
---

# A shortened file name is hidden as an OpenAI key

Seen 2026-12-24: git show --stat cuts long names from the left; a card name with 'task list' in it then started with the last two letters of task and a hyphen, and our shield replaced it with the openai-key marker. Harmless, but it hides file names from the agent. Reported to the shared library as https://github.com/Emasoft/secrets-shield-core/issues/27. No rule is changed in our copy (one codebase, TRDD-RYFF7ZZR). Done when: the adopted library version leaves such a name readable, with a test that a real key form stays hidden.

## Approval log

- 2026-12-24T23:43:42+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
