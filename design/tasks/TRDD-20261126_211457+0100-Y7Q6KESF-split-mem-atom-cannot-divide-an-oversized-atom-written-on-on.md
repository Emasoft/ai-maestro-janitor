---
trdd-id: Y7Q6KESF
title: split-mem-atom cannot divide an oversized atom written on one physical line, so split abstains forever
column: testing
status: tasked
created: 2026-11-26T21:14:57+0100
updated: 2026-12-03T17:31:17+0100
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
- [ ] split-mem-atom can divide a one-line atom at sentence boundaries, or the split candidate step skips atoms it cannot divide and reports them once
- [ ] a memgrep test covers a one-line oversized atom
- [ ] ATOM-WVHB-8CAJ is split or explicitly excluded

## Approval log

- 2026-11-26T21:14:57+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-03 — SCOPE DECIDED: within-line split, guarded (not skip-and-report). Skip-and-report removes the loop but leaves ATOM-WVHB-8CAJ oversized forever and the page over cap, so the cap check keeps re-flagging it; the split is the card's first acceptance branch. Two adversarial review rounds were spent on the design; the revision keeps: one-non-blank-line trigger, sentence-boundary cut, refusal inside bracket/backtick spans and on trailing lesson anchors, non-empty halves with their own messages, and the multi-line path untouched. Verified: the atom is one 1514-char line with no trailing anchor, so the anchor refusal does not make the fallback inert on it.
- 2026-12-03T12:47:31+0100 — column → dev by main-agent@ai-maestro-janitor. scope decided (within-line split, guarded); implementation delegated
- 2026-12-03 — IMPLEMENTED in 8dbcdd82: within-line cut (within_line_cut + span_containing), SplitPoint enum in split_atom_build, doc comment pinning the split_idx contract, three tests (one-line split byte-exact seam, refusals, multi-line regression). cargo test mem_split: 23 passed, 0 failed. The worker's deleted untouched-page assertion was restored and the suite re-run green (it is what uses before/after). ATOM-WVHB-8CAJ live split NOT yet run: re-check the atom immediately before, then --dry-run first.
- 2026-12-03T13:46:13+0100 — column → testing by main-agent@ai-maestro-janitor. implemented in 8dbcdd82; focused tests green
- 2026-12-03 incident: the live split ran the OLD installed memgrep binary (fix committed, not installed) and left the page with an empty first atom. Repaired through memgrep verbs: the content is back as ATOM-7WAK-SH7M (same line, desc, keywords; validate NONE, lint unchanged), damaged atoms deleted, a [^1] lesson recorded. The real split of that atom is still pending a rebuilt binary: cargo install --path scripts/memgrep, re-check the atom, --dry-run, then the live run.
- 2026-12-03 — NIT corrections: the restored atom is ATOM-7WAK-SH7M (synthesis verbs mint ids; type and trdd restored), not ATOM-WVHB-8CAJ. Before any live split, verify the binary carries 8dbcdd82 (memgrep --version or a fresh cargo install --path scripts/memgrep); an unverified binary is a refusal. Blocked on the install step.

## Testing notes

2026-12-03: live within-line split verified on ATOM-ULTP-36OV with a memgrep built from 28bb260 (commit b6a1c64f1). ATOM-7WAK-SH7M still refuses: its single body line ends in the [^1] anchor and no memgrep verb moves an anchor; card stays in testing. PATH memgrep is still the pre-fix 2026-11-16 build.
2026-12-03 correction: checked myself — pre-split ATOM-ULTP-36OV had exactly 1 non-blank body line, so the live split exercised the within-line path; PATH memgrep reports 'memgrep 0.3.0 (e92f82c, 2026-11-16)' (pre-fix). The earlier 'no memgrep verb moves an anchor' came from the agent's report and is unverified: update-mem-atom rewrites an atom in place and may be able to place the [^1] anchor mid-line. NEXT: try that on ATOM-7WAK-SH7M (dry-run), then split it.
