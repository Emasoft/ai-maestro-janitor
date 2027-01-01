---
trdd-id: MJJGPOT4
title: memgrep prose asks the Jev service directly instead of through llm-ext
column: todo
status: tasked
created: 2026-12-27T17:19:48+0100
updated: 2026-12-27T17:19:48+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: refactor
min-approval-requirement: none
scope: project
project-id: ai-maestro-janitor
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-12-27T17:19:48+0100
---

# memgrep prose asks the Jev service directly instead of through llm-ext

Replaces TRDD-Q3SR1ZK2, whose own target is gone: scripts/jev_compact.py and scripts/lib/jev_compaction.py were removed in a5bca9843 (TRDD-5AFVXQKS step C). One direct use of the Jev service is left in the janitor.

## Owner orders

- 2026-11-10 (verbatim): "if you use jev directly somewhere, switch to use it through llm-ext classifiers commands."
- 2026-09-28 (verbatim, on TRDD-JHHD3S4Z): "if there are both, it should use typesafe first, then once the credit of typesafe is exhausted or typesafe server its offline/unreacheable, it should switch to OPENROUTER as fallback."

## Facts

- `memgrep prose` scores every memory note with one yes or no question. scripts/memgrep/src/jev.rs sends those questions straight to api.typesafe.ai or openrouter.ai (lines 236 and 237) with a key from the environment.
- llm-ext has a command for this kind of question, `llm-ext classify questions --json`, which picks the service itself and can answer from a local model.

## To check before building (nothing below is verified)

- Does `classify questions` take many questions in one call, and how many? memgrep sends groups of 16.
- Does it return the raw probability for each question? memgrep ranks by it, with a limit of 0.9.
- Does llm-ext try typesafe first and openrouter second when both keys exist? If not, the order of 2026-09-28 is broken and llm-ext has to be fixed first (an issue on its repository).
- What does a call cost in time against the direct one, on the same 100 notes?

## Design

- A scorer that runs llm-ext takes the place of the two web addresses behind the present scorer interface. The score cache, the warning that note text leaves the machine, and the exit codes stay as they are.
- When llm-ext is missing or gives no answer, the command says so and exits with an error. It never goes back to the direct call in silence, and a missing answer is never read as a yes.
- The gateway address that a user can set by hand stays: it is not a direct use of the Jev service.

## Acceptance

- [ ] The four checks above are answered with numbers on this card
- [ ] No address of a Jev provider is left in the memgrep source outside its tests
- [ ] On the same notes and question, the notes above the limit are the same as with the direct call, or each difference is explained here
- [ ] A test with llm-ext missing: an error and exit code 2, no web call

## Approval log

- 2026-12-27T17:19:48+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
