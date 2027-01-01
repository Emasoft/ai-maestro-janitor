---
trdd-id: Y7Q6KESF
title: split-mem-atom cannot divide an oversized atom written on one physical line, so split abstains forever
column: complete
status: archived
created: 2026-11-26T21:14:57+0100
updated: 2026-12-27T15:56:31+0100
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
approval-datetime: 2026-11-26T21:14:57+0100
implementation-commits: [8dbcdd82]
---

# split-mem-atom cannot divide an oversized atom written on one physical line, so split abstains forever

Observed 2026-11-26: the janitor-memory-split chore found no page over the 36000-byte cap and took the atom branch; the oversized atom ATOM-WVHB-8CAJ is one physical line, and split-mem-atom divides only at line boundaries, so the chore abstained (outcome noop reason=failed). Report: reports_dev/janitor-memory-subconscious-agent/20261126_211243+0100-split-project.md. Every later split dispatch will hit the same atom and abstain again.

## Acceptance
- [x] split-mem-atom can divide a one-line atom at sentence boundaries (8dbcdd82; live on ATOM-ULTP-36OV on 2026-12-03)
- [x] a memgrep test covers a one-line oversized atom (three tests in 8dbcdd82)
- [x] ATOM-WVHB-8CAJ, now ATOM-7WAK-SH7M, needs no split: its clause about the deleted pre-compact-handoff.py moved into a lesson on 2026-12-27, and lint no longer calls it too long

## Approval log

- 2026-11-26T21:14:57+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-03 — SCOPE DECIDED: within-line split, guarded (not skip-and-report). Skip-and-report removes the loop but leaves ATOM-WVHB-8CAJ oversized forever and the page over cap, so the cap check keeps re-flagging it; the split is the card's first acceptance branch. Two adversarial review rounds were spent on the design; the revision keeps: one-non-blank-line trigger, sentence-boundary cut, refusal inside bracket/backtick spans and on trailing lesson anchors, non-empty halves with their own messages, and the multi-line path untouched. Verified: the atom is one 1514-char line with no trailing anchor, so the anchor refusal does not make the fallback inert on it.
- 2026-12-03T12:47:31+0100 — column → dev by main-agent@ai-maestro-janitor. scope decided (within-line split, guarded); implementation delegated
- 2026-12-03 — IMPLEMENTED in 8dbcdd82: within-line cut (within_line_cut + span_containing), SplitPoint enum in split_atom_build, doc comment pinning the split_idx contract, three tests (one-line split byte-exact seam, refusals, multi-line regression). cargo test mem_split: 23 passed, 0 failed. The worker's deleted untouched-page assertion was restored and the suite re-run green (it is what uses before/after). ATOM-WVHB-8CAJ live split NOT yet run: re-check the atom immediately before, then --dry-run first.
- 2026-12-03T13:46:13+0100 — column → testing by main-agent@ai-maestro-janitor. implemented in 8dbcdd82; focused tests green
- 2026-12-03 incident: the live split ran the OLD installed memgrep binary (fix committed, not installed) and left the page with an empty first atom. Repaired through memgrep verbs: the content is back as ATOM-7WAK-SH7M (same line, desc, keywords; validate NONE, lint unchanged), damaged atoms deleted, a [^1] lesson recorded. The real split of that atom is still pending a rebuilt binary: cargo install --path scripts/memgrep, re-check the atom, --dry-run, then the live run.
- 2026-12-03 — NIT corrections: the restored atom is ATOM-7WAK-SH7M (synthesis verbs mint ids; type and trdd restored), not ATOM-WVHB-8CAJ. Before any live split, verify the binary carries 8dbcdd82 (memgrep --version or a fresh cargo install --path scripts/memgrep); an unverified binary is a refusal. Blocked on the install step.
- 2026-12-27T15:56:31+0100 — COMPLETE by main-agent@ai-maestro-janitor. the split of one-line atoms shipped and the last atom is under the limit.

## Testing notes

2026-12-03: live within-line split verified on ATOM-ULTP-36OV with a memgrep built from 28bb260 (commit b6a1c64f1). ATOM-7WAK-SH7M still refuses: its single body line ends in the [^1] anchor and no memgrep verb moves an anchor; card stays in testing. PATH memgrep is still the pre-fix 2026-11-16 build.
2026-12-03 correction: checked myself — pre-split ATOM-ULTP-36OV had exactly 1 non-blank body line, so the live split exercised the within-line path; PATH memgrep reports 'memgrep 0.3.0 (e92f82c, 2026-11-16)' (pre-fix). The earlier 'no memgrep verb moves an anchor' came from the agent's report and is unverified: update-mem-atom rewrites an atom in place and may be able to place the [^1] anchor mid-line. NEXT: try that on ATOM-7WAK-SH7M (dry-run), then split it.

## State

- 2026-12-04T11:14:56+0100 SECOND LIVE FAILURE with the stale binary. The heartbeat's split marker of 11:09 dispatched the memory agent (PROJECT, dispatch 1796378955-c4bf0ed9). It ran split-mem-atom --at 'Channel rule:' on ATOM-YYOJ-3LA3 of bandit-sweep-and-exe-helper with the installed memgrep 0.3.0 (e92f82c, 2026-11-16, which predates fix 8dbcdd82): the dry run planned a split, the real write left the first atom EMPTY and put the whole body in new atom ATOM-GK67-6BP3. The agent repaired it with replace-mem-topic and update-mem-atom. Checked by the main session before commit 538989a7: first body, a space, second body equal the committed body exactly (400 + 1 + 2592 = 2993 characters); validate NONE; lint --no-fix shows 4 atom-oversized INFO on the page (3VL6-B376 2575, GK67-6BP3 2592, 7I1J-KSCF 2659, 7WAK-SH7M 1514). The page's own lesson 1 (ATOM-NNTO-1H22, 2026-12-03) records this same failure; the agent did not read it first. Cost: 263102 subagent tokens, 30 tool uses, 233 s. The agent filed GitHub issue 413 on this repository for it; by the facts above that issue describes a defect already fixed in source and not installed (no comment posted by the main session: GitHub posting waits for the owner). STOPGAP: a split-atom refusal was recorded for bandit-sweep-and-exe-helper.md (PROJECT, ledger under the volume spelling of the root) so the chore is not dispatched at this page again while its bytes are unchanged; split-atom records do not expire on a clock. CLEAR IT with scripts/memory_refusal_cli.py clear --intervention split-atom --scope PROJECT --root <PROJECT memory root> --page bandit-sweep-and-exe-helper.md once a memgrep containing 8dbcdd82 is installed. OPEN: no install was done (a cargo build under the load pause, and HEAD also carries the unreviewed 956309d6); other pages with a one-line oversized atom in USER or LOCAL scope are not covered by this record; the split skill has no check that the installed binary contains the fix; validate and lint do not flag an atom with an empty body.
- 2026-12-04T11:18:07+0100 CORRECTIONS to the 11:14 line after the harness review. (1) Fix 8dbcdd82, commit message read whole: for a body of one non-blank line with a literal --at, the split lands after the first sentence boundary past the literal and refuses a cut inside a bracket or backtick span, an empty half, or a line ending in lesson anchors. That is the case that failed at 11:09, so the split itself is LIKELY fixed, by the commit message; no binary with the fix was run on that atom. Three other points of GitHub issue 413 are OPEN and not covered by that message: validate and lint are silent on an atom with an empty body; update-mem-atom --body-file refuses an empty body span, so a verb cannot repair it; whether a regression test for the --at substring case exists (tests unread). The issue was posted by the memory agent the main session dispatched, with no posting limit in its prompt. (2) A build with the fix already exists: reports_dev/janitor-memory-subconscious-agent/build/scripts/memgrep/target/release/memgrep reports 'memgrep 0.3.0 (f3fa742, 2026-12-04)'; git merge-base says 8dbcdd82 is an ancestor of f3fa742 and of the parent of 956309d6, so that build has the split fix and not the unreviewed downward-link gate. Installing it needs no cargo build. NOT DONE: the install; it replaces a machine-wide tool, so it goes in a reviewed proposal turn. (3) The stopgap is checked for one path only: memory_content_precheck.py split_has_work (read 300-337) skips a page with a live split-atom refusal in its over-budget-atom branch, and memory_refusal_cli.py check reports the page refused. It does not cover the over-cap-page branch, and how the split skill picks its atom was not read. TWO FAILURE PATHS of the stopgap: any byte change to the page re-arms the chore while the binary is still stale; and after an install the record stays until someone clears it, hiding three over-budget atoms (3VL6-B376, GK67-6BP3, 7I1J-KSCF). (4) The main session's dispatch prompt carried no warning about one-line atoms or the stale binary, although this card was in its in-progress list; every split prompt gets that warning until an install. (5) No net progress: four atoms were over budget before and four after (GK67 2592 in place of YYOJ 2993). (6) OWED on the page: ATOM-YYOJ-3LA3 kept all thirteen keywords although most of those facts moved to ATOM-GK67-6BP3, whose desc and ten keywords cover only the channel rule. (7) Commit 538989a7's message omits two changes: the first atom's marker date (2026-11-19 to 2026-12-04) and one removed blank line. (8) This State section sits at the end of the card; the STATE head block under the title is still owed.
- 2026-12-27, main-agent@ai-maestro-janitor: closed. The refusal recorded for bandit-sweep-and-exe-helper.md lapses by itself when this change reaches the main folder, because the bytes of the page differ then; its three other long atoms (3VL6-B376, GK67-6BP3, 7I1J-KSCF) become split candidates again. The missing check for an atom with an empty body is TRDD-GP0DBNDX.
