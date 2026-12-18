---
trdd-id: GV3PS7KV
title: A memgrep atom write verb records the source note of a mirrored atom
column: todo
status: tasked
created: 2026-12-18T12:21:35+0100
updated: 2026-12-18T12:21:35+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: feature
min-approval-requirement: none
scope: project
project-id: ai-maestro-janitor
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-12-18T12:21:35+0100
---

# A memgrep atom write verb records the source note of a mirrored atom

GitHub issue 363, comment of 2026-12-18. The harvest chore mirrors a harness note into a wikimem atom, but neither memgrep new-mem-atom nor update-mem-atom has an option for claude_mem_ref or claude_mem_hash (both --help texts read on 2026-12-18), so the harvested atom carries no provenance. Add the options to the write verbs and pass them from skills/janitor-memory-harvest.

## Approval log

- 2026-12-18T12:21:35+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
