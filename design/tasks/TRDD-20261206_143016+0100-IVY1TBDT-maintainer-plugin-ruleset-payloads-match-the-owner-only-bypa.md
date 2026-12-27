---
trdd-id: IVY1TBDT
title: Maintainer plugin ruleset payloads match the owner-only bypass baseline
column: backburner
status: tasked
created: 2026-12-06T14:30:16+0100
updated: 2026-12-27T15:14:37+0100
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
approval-datetime: 2026-12-06T14:30:16+0100
parent-trdd: I0GZS7XT
relevant-rules: [39.1, 40.1]
derived: true
pre-block-column: todo
unblock-when: [date:>=2027-01-26]
review-after: 2027-01-26
---

# Maintainer plugin ruleset payloads match the owner-only bypass baseline

Derived from TRDD-I0GZS7XT (PRRD G39.1, G40.1). ai-maestro-maintainer-agent 1.15.0 skills/workflow-protect-branch/references/instructions.md writes baseline-history-protect with non_fast_forward (:33, :640), baseline-tag-protect with bypass_actors [] (:66-90, :316-335), and pull_request always (:280-310). Fleet shows the maintainer shape on several repos; the two appliers overwrite each other. Align both payloads (owner admin bypass on all three, no tag lock on the owner). Different project: file an issue on its Emasoft repo; no direct edit of its tree.

## Approval log

- 2026-12-06T14:30:16+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-26T07:42:22+0100 — column → blocked by main-agent@ai-maestro-janitor. waits for a live event, see Parked 2026-12-26; re-check 2027-01-26
- 2026-12-27T15:14:37+0100 — column → backburner by main-agent@ai-maestro-janitor. waits for a date and a live event, not for a blocker; see Parked 2026-12-26, look again on 2027-01-26

## Parked 2026-12-26

No work is left here; one real event is missing: The maintainer plugin ships aligned payloads: `gh issue view 49 --repo Emasoft/ai-maestro-maintainer-agent --json state` returns CLOSED and a version above 1.15.0 carries the fix. Look again on 2027-01-26, or earlier when the event is seen.
