# Ticket T-69GF2ZXV evaluation (2026-12-04)

Ticket: memgrep has no verb to move an uncited page-level footnote lesson; also consolidate lists deleted-page tombstones as candidates.

VERDICT: superseded. Two parts, two answers.

## Part 2 - consolidate lists tombstones: FIXED
- Commit 3c83badd4 "fix(memory): a merged-away tombstone is never a consolidate merge leaf (janitor ticket T-69GF2ZXV)" is an ancestor of HEAD 22c482052 (git merge-base --is-ancestor, exit 0).
- Regression tests in b89c7ab02 (tests/test_memory_candidates_cli.py). NOT run: the repo rule allows tests only before a push. So the fix is present in HEAD; its tests are unverified.

## Part 1 - uncited page-level lesson has no move verb: STILL REAL, needs source change
- memgrep --help lists no verb that moves a bare page-level footnote. migrate-mem-atom --help says it moves an ATOM and its lessons only.
- Live evidence: janitor-has-no-off-switch-but-disarm.md has footnotes [^2] at line 54 and [^3] at line 60 (ATOM-NOSW-9RMV, ATOM-NOSW-4KPT). Neither is cited in the body. The ticket named these same lines.
- The relocate candidate CLI returned EMPTY output with exit 0 for PROJECT scope. I could not tell whether lint found nothing or the lint call failed closed. So it does not prove the gap closed, and it is a second, unproven defect candidate.
- The remedy is a source change (a new memgrep verb, or a link-and-leave path in the relocate skill). The link-and-leave path is NOT verified: I did not check the relocate skill for a fallback. Under the evaluator rules a source change is required, so the verdict is superseded with a NEEDS-TRDD line; the skill check is a follow-up (see below).

NEEDS-TRDD: Give memgrep (or the relocate skill) a gated way to resolve a page-level footnote lesson that no atom cites: either move it to a named page or attach it to an atom, with a link left behind. Then make relocate_lesson_findings report reliably. Acceptance: relocate can finish janitor-has-no-off-switch-but-disarm (lessons [^2] and [^3]) without a refusal. Also investigate why relocate_candidates prints nothing for PROJECT scope while those footnotes are uncited (possible silent fail-closed when lint fails). Evidence: reports_dev/janitor-memory-subconscious-agent/20261127_081558+0100-relocate-project.md.

## Commands run (all read-only except the noted run)
- ticket_cli show T-69GF2ZXV
- tldr body of both cited evidence reports
- memgrep --help; memgrep migrate-mem-atom --help
- git log --grep, git merge-base --is-ancestor 3c83badd4 HEAD, git show --stat
- tldr search on janitor-has-no-off-switch-but-disarm.md for footnote citations
- memory_candidates_cli.py --help, and --intervention relocate --scope PROJECT. This run calls memgrep lint, which can autofix. Check after the run: git status on the memory dir showed no tracked change, and no page had an mtime after the run (the one page touched today, ubs-partial-scan-pre-commit-gate.md, predates it). Page content before the run was not hashed, so no content-level proof.

## Disclosures
- A tldr search of the memgrep source tree ran over 8 minutes. It was my own read-only process (pid 29868); I stopped it with kill. Its output file is empty.
- I wrote a scratch file, reports_dev/ticket-evaluator/scratch-candidates-help.txt (memgrep CLI help text, no data). It sits outside the evaluator write area (scratch belongs in the working directory). Not deleted: deletions are forbidden here. Owner may remove it.

## Follow-ups (not done)
- SETTLE WITH the link-and-leave check was NOT run. The peer session asked for no new scans while the Mac is swap-thrashing. To run later: tldr search --regex "reference-mem-topic|link" <repo>/skills --lang markdown -k 1000
- Closure wording (recorded on the ticket): "Tombstone half fixed by 3c83badd4 (ancestor of HEAD)". It does not claim the tests pass.
- Load request from the peer llm-externalizer session (04:03): this evaluator started no new processes after it. Its one earlier runaway search (pid 29868) was stopped and is gone. Its background task had completed. No git write was made, so there was nothing to commit.
