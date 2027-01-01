# T-N5ECE9K0: HOOK-003 autorecall recall timeout (ticket evaluation)

## Verdict
superseded. Closed with ticket_cli close --status superseded (exit 0). The covering change is commit f3fa742cd on release/janitor-next, which removes the recall subprocess and the HOOK-003 emitter from the source. The condition still occurs at runtime in the installed plugin copy until a release carrying that commit is installed.

## Is the condition still occurring?
Yes, at the last check.
- findings-ledger.ndjsonl has one HOOK-003 row after the ticket last-entry date (2026-11-20): ts 1796257212 = 2026-12-03T01:20:12+01:00, same message "memgrep recall exceeded its 4s internal limit".
- .janitor/state/autorecall-hook003-seen.txt (15 lines) has new trip-day keys 2026-11-27, 11-28, 11-29 and 12-03. The prior repair report (2026-11-27) recorded the last key as 11-20.

## Cause
The producer is scripts/hooks/on-prompt-submit-autorecall.py. It ran memgrep recall as a subprocess with a 4.0 s wall limit (_TIMEOUT_S) over explicit note file paths. Under host load (33 to 70 in the prior measurement) recall took 2 to 3 s and tripped the limit, then recorded HOOK-003 once a day. The prior report and card ZYX8B2RA cover the walk and index details.

## Source state (read-only checks)
- Commit f3fa742cd, 2026-12-04 01:28 +0100, "fix(memory): inject only the recall invite, no automatic note rows". It removes _recall and the HOOK-003 timeout path and moves tests/test_autorecall_hook003.py to .trashcan.
- git merge-base --is-ancestor f3fa742cd HEAD: true (HEAD fe63ebe on release/janitor-next).
- The working-tree hook matches HEAD (git status shows no change to it). tldr read of the file shows no memgrep subprocess and no ledger write. No HOOK-003 emitter remains in scripts/.
- The installed copy differs. ~/.claude/plugins/cache/ai-maestro-plugins/ai-maestro-janitor/3.11.1/scripts/hooks/on-prompt-submit-autorecall.py still contains the recall subprocess and the HOOK-003 emitter (cmp differs from the repo file). I did not check which cache version is the enabled one; I only checked 3.11.1 because plugin.json in the repo is 3.11.1.

## Why not resolved, invalid or parked
- resolved: the condition still occurs in the installed copy, so it is not proven gone.
- invalid: the trips are real.
- parked: a software remedy exists in the repo (f3fa742cd).

## Commands run
- ticket_cli show T-N5ECE9K0 (read)
- tldr body of the hook file (read)
- grep of the ledger and seen file, python epoch conversion (read)
- git log, git show --stat, git status, git merge-base (read only)
- trddgrep show ZYX8B2RA (read); it is blocked by 6NMQ95TQ and its fix plan (index or walk in memgrep) is not applied
- ticket_cli retry T-N5ECE9K0: exit 0, status open
- ticket_cli start T-N5ECE9K0: exit 1, "REFUSED: T-N5ECE9K0 is open, not dispatched"
- ticket_cli close T-N5ECE9K0 --status superseded: exit 0

## Tooling defect for the janitor owner (not filed; no GitHub posting in this run)
- retry sets the ticket to open, and start accepts only dispatched or in_progress. So the instructed retry then start sequence cannot succeed. The guard was not bypassed. close is accepted from open.
- The stored resolution is cut to 200 characters by tickets._clean, so long resolutions are truncated in show.

## Reopen condition
If the installed plugin is upgraded to a release containing f3fa742cd and a HOOK-003 key dated after 2026-12-03 still appears in autorecall-hook003-seen.txt, the finding is real again and needs a new ticket.

## Not checked
- Whether ZYX8B2RA fault in memgrep use_index with two directories still matters for other callers (it is not this ticket condition).
- Whether the release pipeline will ship f3fa742cd. No publish, push or cache change was made.
