---
trdd-id: 4L1WH1K3
title: Janitor keeps cross-session messages between agents deliverable and fixes a refusing setting
column: todo
status: tasked
created: 2026-12-12T13:47:41+0100
updated: 2026-12-12T13:47:41+0100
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
approval-datetime: 2026-12-12T13:47:41+0100
---

# Janitor keeps cross-session messages between agents deliverable and fixes a refusing setting

Owner order 2026-12-12 (verbatim): "the janitor must ensure that all communication between agents is ensured! check if the settings in settings.json are allowing by default the messages between agents in all circumstances. check and fix this."

Verified 2026-12-12: the user settings hold crossSessionInbound accept and a SendMessage allow rule, but eight project-local files (.claude/settings.local.json in SVG-MATRIX, SVG_PROCESSING, SKIA-BUILD-ARM64, TEXT2PATH/text2path, SKILL_FACTORY, SMART_MEDIA_MANAGER, SVG-BBOX, SVG_FBF_PROJECT/svg2fbf, written Aug 20 and Oct 27) set refuse, and per the Claude Code docs a refuse in project or local settings wins over every other source, so those sessions drop every message (a peer message to SVG-BBOX was refused today). The janitor does not write or check this key (no hit in scripts or hooks). Another cause of lost messages: in a session that bypasses permission prompts, the default holds a message for a dialog that expires after five minutes.

Done today: a worker flips the eight values to accept (report in reports_dev/settings-inbound/). Work left: (1) a detector that scans the user settings and every project's settings and settings.local.json for crossSessionInbound refuse or hold, a deny rule on SendMessage or ListAgents, and a short dialogExpiry, and reports them; (2) a repair path through a skill with a plan first, editing only that key; (3) decide whether the janitor may set crossSessionInbound accept and dialogExpiry never in the user settings; (4) tests. The owner's order covers fixing the key; a new automatic writer of settings needs its own decision. Not started.

## Approval log

- 2026-12-12T13:47:41+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
