---
trdd-id: V4DQJ1NV
title: The janitor must fix a missing gitignore rule for credential files by itself instead of filing a low advisory
column: dev
status: tasked
created: 2026-11-29T05:52:27+0100
updated: 2026-11-29T14:25:56+0100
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
approval-datetime: 2026-11-29T05:52:27+0100
---

# The janitor must fix a missing gitignore rule for credential files by itself instead of filing a low advisory

## Approval log

- 2026-11-29T05:52:27+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-11-29T05:52:58+0100 — column → dev by main-agent@ai-maestro-janitor. owner order 2026-11-29: the janitor owns the gitignore and must fix credential rules itself

## STATE

OWNER, 2026-11-29 (verbatim): "you are crazy.. i just got wind of a project (fastedit) where the janitor forgot to add the .env files to the gitignore!!! the janitor has the responsibility for handling the .gitignore and the git pre-commit hook! what it is doing failing like that?"
Measured 2026-11-29: scripts/detectors/gitignore-coverage.py only prints a bracketed advisory line (no severity, no fix); the quiet filter records it as LOW ADVISORY-GITIGNORE-COVER without printing; ledger-to-card turned it into a LOW proposal (fastedit TRDD-E5YMLIL1, 2026-11-27) that waits for approval; /janitor-gitignore-fix needs the owner's confirmation. So a missing .env rule in the public fastedit repo stayed unfixed for 76 days (first ledger entry 2026-09-14, by the fastedit session's report).
Measured 2026-11-29 on one development machine: about half of its repos have no rule ignoring .env, and a few track credential-shaped files; the per-repo list stays in LOCAL scope.
Fix: the credential classes of lib/gitignore_coverage.py (dotenv files, private keys and key stores, credential files) are the janitor's own duty: a missing rule is fixed automatically (append a marked block to .gitignore and commit that file by name, through the same background repair agent as the pre-commit gate, TRDD-DCAE3039), detected on every prompt armed or not, and reported as HIGH on every fire until fixed. A tracked credential file is never deleted or untracked automatically: it is reported as HIGH for a human decision (git rm --cached, then rotation if real).
