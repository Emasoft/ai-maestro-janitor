---
trdd-id: 7WQMGW7M
title: A shortened file name is hidden as an OpenAI key
column: cancelled
status: archived
created: 2026-12-24T23:43:42+0100
updated: 2026-12-26T19:32:34+0100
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
- 2026-12-26T19:32:34+0100 — CANCELLED by main-agent@ai-maestro-janitor. no change: the secret pattern is not loosened; the owner may reverse it.

## Decision 2026-12-26

NO CHANGE. The openai-key rule stays as it is; a shortened file name that starts with sk- can be hidden by mistake, which is harmless.
Decided by the main agent, not by the owner, under the standing orders to decide itself and never to loosen the shield, widen access, spend more or change a default unasked. The owner can reverse it at any time: that would be a new card.
