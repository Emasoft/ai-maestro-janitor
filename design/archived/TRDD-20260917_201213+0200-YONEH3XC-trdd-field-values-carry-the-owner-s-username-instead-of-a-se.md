---
trdd-id: YONEH3XC
title: TRDD assignee/current-owner field values carry the owner's username instead of a session or role name
column: complete
created: 2026-09-17T20:12:13+0200
updated: 2026-12-27T11:57:58+0100
current-owner: janitor-main-session
created-by: janitor-main-session
task-type: docs
min-approval-requirement: none
assignee: janitor-main-session
mandate: true
mandated-by: none
approved: true
approval-judge: janitor-main-session
approval-datetime: 2026-09-17T20:12:13+0200
priority: low
status: archived
---

# TRDD assignee/current-owner field values carry the owner's username instead of a session or role name

## Approval log

- 2026-09-17T20:12:13+0200 — MANDATE issued by janitor-main-session (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-09-17T20:24:52+0200 — scope note: the 9-card count grepped design/tasks and design/archived only; the fix step must also sweep design/proposals and design/refused (review finding, janitor-main-session)
- 2026-09-17T20:32:26+0200 — YONEH3XC: 5 cards rewritten (assignee/current-owner -> janitor-main-session, mechanical --no-bump), 4 terminal cards left as-is and noted (card has no acceptance box) (janitor-main-session)
- 2026-12-27T11:57:58+0100 — COMPLETE by main-agent@ai-maestro-janitor. no open card holds the name; code and tests are on TRDD-7H0SXJVW.

## Description


Nine cards under design/ carry the owner's bare macOS username (grep -lE '^(assignee|current-owner): *<owner-login>' design/tasks/*.md design/archived/*.md) in the role-shaped assignee or current-owner field: TRDD-5A4SGMD6, TRDD-ECHOKVZC, TRDD-WY198OIP, TRDD-RMX0IE72, TRDD-V3BQT7QE, TRDD-11GAS4LC, TRDD-6P0KUSO9, TRDD-2MLFZ7DL, TRDD-FKY3NXB8.
CPV's path rules do not flag a bare name (no home-path prefix) and every release since May shipped them, so this is not a publish blocker. But the reports-and-memory rule lists a username as a red flag for anything pushed to a shared repo, and the mono-agent kanban convention wants a session or role name in assignee/current-owner (this session's own cards use janitor-main-session).
Fix: for each of the nine cards, trddgrep set <id> <field> janitor-main-session --no-bump (mechanical repair, no fact change) on assignee/current-owner ONLY.
Do NOT touch created-by or approval-judge — those are provenance (who mandated the card, who judged the approval), and rewriting them falsifies history the same way the card already refuses for approval-log lines. Do NOT touch the prose Approval log lines recording who approved a MANDATE (e.g. 'MANDATE issued by the owner's bare macOS username') — those are historical facts about who approved, not a field to normalize; the Approval log is append-only and exempt from terminal-column freezes.
2026-10-05 — still carrying the login and on no other task: one archived card (350W5II2, the tool refuses edits there), one file under tests (not inspected: may be a deliberate fixture), the write-once fields created-by and approval-judge on four cards, and the body text of five cards. On the four cards assignee and current-owner now hold the agent identity the tool accepts on new cards.


## Acceptance checklist

retro-fitted from commit subjects; original criteria unreadable (no STATE block)
- [x] TRDD assignee/current-owner fields carry a session/role label instead of the owner's username — evidence: commit e1b0c532 (subject only, not verified against original criteria)
- [x] docs updated to reflect the new field convention — evidence: commits 898f640d, b7602496, 40814ce8 (subjects only, not verified against original criteria)
2026-10-05 — the login had recurred in the frontmatter of 5 newer cards (ids: D7RLXAN1, R9UXOSR5, IYNS7H83, A8DRRW0I, 350W5II2); on 2026-10-05 the assignee and current-owner fields of four of them were relabelled to user through the card tool (the tool refuses Emasoft as an identity). The created-by and approval-judge fields (write-once) and the archived card 350W5II2 were refused by the tool and still carry the login. Root cause (the card tool defaults those fields to the OS login) is unfixed and belongs upstream; until it is fixed every new card must pass an explicit author. The card returns to todo for that upstream report and the unticked documentation box.
2026-12-27, main-agent@ai-maestro-janitor, evidence for the two boxes. Box 1: no identity field of a card in design/tasks or design/proposals holds the login; the owner's first name and the account label made from their mail address were replaced by 'account A' and 'account B' in twelve cards, 83 places, and nothing else on those lines changed. Box 2: the field convention stood in rules/references/trdd-design-tasks-full.md before this card; the three commits named there did not change it.
2026-12-27, main-agent@ai-maestro-janitor, not done: 18 archived cards still hold the name, five of them in an identity field, because the card tool refuses every edit there; they are public in the git history. Code and tests are on TRDD-7H0SXJVW.

## Owner directive 2026-09-23 (verbatim)

- Owner directive 2026-09-23 (verbatim): "can you stop using my name in the TRDDs? USE \"user\" or \"Emasoft\"."
- This supersedes the Description's "Do NOT touch created-by or approval-judge" and "Do NOT touch the prose Approval log lines": the name is relabelled to Emasoft (same person, public identity), so no provenance is falsified. Root cause is in ai-maestro scripts/trddgrep.mjs:1096 and :1278 (author/approver default to process.env.USER); until fixed there, every trddgrep new passes --author Emasoft and every move passes --approver Emasoft.
- Historical "by Emasoft" approval-log lines include moves made by Claude sessions under the old $USER default; they are not individually attributable.
- The relabel bumped updated: on cards whose Approval-log lines were edited (trddgrep edit has no --no-bump); those bumps carry no change of fact. The blocker-probe "never run through a shell" claim was checked against trddgrep's source only, not the janitor detectors.
2026-10-18 CHECK (main session): no card created after 2026-09-24 carries the OS login in assignee, current-owner, created-by or approval-judge (grep over design/tasks and design/proposals only, design/archived not searched; 2 cards remain, D7RLXAN1 and IYNS7H83, both created 2026-09-24, login only in created-by and approval-judge). trddgrep move now refuses to run without --approver or AID_AUTH ('refusing to guess who is writing'), so the $USER default this card blamed appears fixed for moves on this host (the refusal names a guard for machines that host the ai-maestro harness, so elsewhere is untested); whether 'new' still defaults --author was not tested. Relabelling the two cards' fields to Emasoft per the owner directive was REFUSED by trddgrep edit: 'created-by: is write-once' and 'approval-judge: is written only by the create/approve code paths'. The archived 350W5II2 is frozen. These three need the owner's call: accept them as historical, or a tool-level override upstream.

2026-10-19 22:40 — Probe (main session, worker): `trddgrep new` now REFUSES to run without `--author` on this machine — "refusing to guess who is writing", exit 2 — same refusal-to-guess identity gate as `move`. The `$USER` default is gone from all three files (`trddgrep.mjs`, `trdd-identity.ts`, `trdd-create.ts`; grepped: zero hits of `$USER`/`process.env.USER`/`os.userInfo`). The registry-gated `main-agent@<project-id>` default remains but is unreachable on this host; it fires by design on harness hosts whose `~/.aimaestro/agents/registry.json` carries no rows (untested); hosts with registry rows other than this one were not tested. Live-tested twice in scratch design dirs with a bare invocation and a PRRD carrying a project-id: both exited 2, no card created. Report: reports_dev/20261019_223950+0200-yoneh3xc-new-author-probe.md (ai-maestro#168).
