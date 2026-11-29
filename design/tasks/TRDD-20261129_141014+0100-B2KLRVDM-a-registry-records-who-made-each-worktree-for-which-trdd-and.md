---
trdd-id: B2KLRVDM
title: A registry records who made each worktree, for which TRDD and why
column: design
status: tasked
created: 2026-11-29T14:10:14+0100
updated: 2026-11-29T14:19:27+0100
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
approval-datetime: 2026-11-29T14:10:14+0100
parent-trdd: H5XZFU8C
derived: true
---

# A registry records who made each worktree, for which TRDD and why

Child of TRDD-H5XZFU8C. Owner order: see the parent card (verbatim, 2026-11-29).

## Scope
Record why each worktree exists: who made it, from which session, for which TRDD, and its aim.

## Requirements
1. A registry in the janitor DATA dir, one record per worktree path.
2. Fed at creation where a hook sees it (SubagentStart of an agent with worktree isolation, the janitor own creators); verify per hook event on the current Claude Code build which ones fire inside a git repo.
3. Fallback for worktrees made by hand (git worktree add): infer the TRDD from the branch name, the aim from the first commit subjects, the creating session from the transcript line that ran the command; mark the record inferred.
4. A worktree with no record and no inference is unknown-purpose and is asked about once.
5. Purpose data read from transcripts stays in the janitor DATA dir (LOCAL), never in a PROJECT file.

## Acceptance
- [ ] registry written for an Agent-tool worktree and for a hand-made one (inferred)
- [ ] tests; the inventory report shows the purpose column

## Approval log

- 2026-11-29T14:10:14+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
