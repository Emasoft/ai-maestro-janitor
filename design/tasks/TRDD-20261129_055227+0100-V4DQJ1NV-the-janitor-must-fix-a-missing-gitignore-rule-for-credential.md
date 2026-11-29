---
trdd-id: V4DQJ1NV
title: The janitor must fix a missing gitignore rule for credential files by itself instead of filing a low advisory
column: human_review
status: tasked
created: 2026-11-29T05:52:27+0100
updated: 2026-11-29T15:53:28+0100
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
- 2026-11-29T15:26:22+0100 — column → testing by main-agent@ai-maestro-janitor. Code lands in release 3.11.0 (feat 8318e255b, fix b61443fdf, test ec424f829); the field check after the release decides complete.
- 2026-11-29T15:41:52+0100 — correction by main-agent@ai-maestro-janitor: the 2026-11-29 pre-push history scrub rewrote the hashes in the line above; the same commits are now feat 4f4776459, fix c221607a6, test 621e5dcc2. Code check (reports_dev/sonnet-worker/20261129_154036+0100-v4dqj1nv-clauses.md): auto-fix, never-untrack and HIGH for a tracked credential file ship as written; two clauses ship narrower than this card's Fix text: the prompt check runs armed or not but at most once per 10 minutes (30-minute backoff after it asks for a repair), and the HIGH report repeats on each hourly detector run, not on every heartbeat fire. The card stays in testing until those two are accepted or changed.
- 2026-11-29T15:53:28+0100 — column → human_review by main-agent@ai-maestro-janitor. Waits for the owner's decision on two clauses that ship narrower than the card's Fix text (prompt check at most once per 10 minutes; HIGH repeated per hourly detector run); nobody is testing it, so testing was the wrong column.

## STATE

OWNER, 2026-11-29 (verbatim): "you are crazy.. i just got wind of a project (fastedit) where the janitor forgot to add the .env files to the gitignore!!! the janitor has the responsibility for handling the .gitignore and the git pre-commit hook! what it is doing failing like that?"
Measured 2026-11-29: scripts/detectors/gitignore-coverage.py only prints a bracketed advisory line (no severity, no fix); the quiet filter records it as LOW ADVISORY-GITIGNORE-COVER without printing; ledger-to-card turned it into a LOW proposal (fastedit TRDD-E5YMLIL1, 2026-11-27) that waits for approval; /janitor-gitignore-fix needs the owner's confirmation. So a missing .env rule in the public fastedit repo stayed unfixed for 76 days (first ledger entry 2026-09-14, by the fastedit session's report).
Measured 2026-11-29 on one development machine: about half of its repos have no rule ignoring .env, and a few track credential-shaped files; the per-repo list stays in LOCAL scope.
Fix: the credential classes of lib/gitignore_coverage.py (dotenv files, private keys and key stores, credential files) are the janitor's own duty: a missing rule is fixed automatically (append a marked block to .gitignore and commit that file by name, through the same background repair agent as the pre-commit gate, TRDD-DCAE3039), detected on every prompt armed or not, and reported as HIGH on every fire until fixed. A tracked credential file is never deleted or untracked automatically: it is reported as HIGH for a human decision (git rm --cached, then rotation if real).
