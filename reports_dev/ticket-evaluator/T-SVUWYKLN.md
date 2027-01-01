# T-SVUWYKLN: evaluator report (2026-12-04)

Verdict: superseded. Covered by TRDD XTLAI4IJ (USER design/tasks, backburner, mandate true). The remedy needs owner decisions and source changes, so it is not a bounded fix.

## Checked (read-only)
- Ticket: ticket_cli.py show T-SVUWYKLN. Condition: ADVISORY-MEMORY-LIBRARIA from memory-librarian, carded as LEDGER-001.
- Condition still occurs: findings-ledger.ndjsonl (516 lines, 108 KB) holds memory-librarian advisory entries at lines 138 (ts 1796035849, about 2026-11-30 UTC) and 510 (ts 1796348156, about 2026-12-04 02:23 UTC). Counts change between them (link/sync 113 then 114). The line numbers cited by the prior repair report (342, 410, 566) no longer match this file (516 lines), so the ledger was rewritten or compacted since.
- Prior repair report reports_dev/janitor-repair-agent/20261128_151842+0100-T-SVUWYKLN.md: outcome failed, owner design decision. Read in full. Its claims below were re-checked.
- Emitter scripts/detectors/memory-librarian.py: _candidate_fingerprint (about line 1825) and _run (1876 to 1964) write the proposal and print one finding line per new candidate set. Re-emission on every corpus change that alters the set. Verified the print near line 1960 and the fingerprint function. The emit_once call site was not re-read.
- Routing scripts/detectors/ledger-to-card.py: _GROUP_BY_SRC puts memory-librarian in the JANITOR group (line 61). _group_of (lines 126 to 127) returns _GROUP_BY_SRC.get(src, PROJECT), keyed on src alone. Verified by tldr definition-style search and body read.
- TRDD XTLAI4IJ names this exact class (ledger-to-card carding memory-librarian advisories that ask for corpus judgment, not a code fix). Its open owner questions 1 to 3 cover forward refs and orphans, churn-only advisories versus the memory chore, and one-sided link checks on symlinks into another scope.
- Related TRDD H4Z71S3G covers the same routing problem for daemon escalations.

## Why this verdict
- Not resolved: the condition still occurs (line 510 is today).
- Not invalid: the findings are real corpus state (unresolved and broken links, orphans, one-sided links). One candidate false positive, prrd-golden-silver-rules.md (symlink into another project), is recorded in XTLAI4IJ. It does not invalidate the advisory class.
- Not parked: a software remedy exists in principle (routing per code, or a churn-only rule), but it needs the owner decisions in XTLAI4IJ and a source change.

## NEEDS-TRDD
NEEDS-TRDD: none new. The open questions are XTLAI4IJ questions 1 to 3. Answering them decides the routing and the detector rule. Then a source change in ledger-to-card.py and memory-librarian.py can follow.

## Actions
- No file edited, deleted or moved. No git write. No push, no GitHub post. No memory write.
- Scratch copies only, in bg-scratch/eval-t-svuwykln/.
- Verdict written with ticket_cli close --status superseded.
