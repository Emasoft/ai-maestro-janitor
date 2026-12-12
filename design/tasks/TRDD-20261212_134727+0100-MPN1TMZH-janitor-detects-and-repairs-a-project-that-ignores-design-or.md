---
trdd-id: MPN1TMZH
title: Janitor detects and repairs a project that ignores design or reports, or tracks the _dev folders
column: todo
status: tasked
created: 2026-12-12T13:47:27+0100
updated: 2026-12-12T13:47:27+0100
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
approval-datetime: 2026-12-12T13:47:27+0100
---

# Janitor detects and repairs a project that ignores design or reports, or tracks the _dev folders

Owner order 2026-12-12 (verbatim): "why most claudes don't know that the design and reports folder must be git tracked? the janitor itself must set them correctly proactively." And: "design and reports/ are both project scoped and should be both git tracked in full. design_dev/ and reports_dev/ must be gitignored instead, since they are local scoped. .claude is a mixed bag. some parts project scoped must be gittracked, but most of it is gitignored."

Verified 2026-12-12: the janitor's private-class table (scripts/lib/gitignore_coverage.py) covers the _dev folders and protects design/ and .claude/project/memory/ from being proposed for ignoring, but nothing reports a project where design/ or reports/ is IGNORED, in .gitignore or in .git/info/exclude (the SVG-BBOX project had reports/ in .git/info/exclude), or where a _dev folder is TRACKED. Nothing states the scope of the parts of .claude/ either.

Work: (1) a detector that asks git (git check-ignore -v, never string matching) whether design/ and reports/ files are ignored and whether any file under a _dev folder is tracked, and reports the source of the ignore line; (2) repair through the existing /janitor-gitignore-fix flow, plan first; a line in .git/info/exclude is reported to the owner, not edited; (3) a rule or rule line stating the .claude/ split (tracked: project/memory/ and settings.json, agents, skills, commands by Claude Code convention, to be confirmed; ignored: settings.local.json, local/, worktrees, server-seeded rule overlays after checking what they are); (4) tests with a real temp git repo. Not started.

## Approval log

- 2026-12-12T13:47:27+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
