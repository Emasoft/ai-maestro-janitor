---
trdd-id: GV3PS7KV
title: A memgrep atom write verb records the source note of a mirrored atom
column: complete
status: archived
created: 2026-12-18T12:21:35+0100
updated: 2026-12-26T06:18:19+0100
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
approval-datetime: 2026-12-18T12:21:35+0100
---

# A memgrep atom write verb records the source note of a mirrored atom

GitHub issue 363, comment of 2026-12-18. The harvest chore mirrors a harness note into a wikimem atom, but neither memgrep new-mem-atom nor update-mem-atom has an option for claude_mem_ref or claude_mem_hash (both --help texts read on 2026-12-18), so the harvested atom carries no provenance. Add the options to the write verbs and pass them from skills/janitor-memory-harvest.

## Approval log

- 2026-12-18T12:21:35+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-26T06:18:19+0100 — COMPLETE by main-agent@ai-maestro-janitor. Both atom write verbs take the two provenance options, and the harvest skill passes them. The skill commit is on X but not yet in v3.13.4. Board review of 2026-12-26, confirmed by a second agent..

## Closing evidence 2026-12-26

Second agent, by reading only, no tests run by it: No gap found. new-mem-atom and update-mem-atom take --claude-mem-ref and --claude-mem-hash (memory.rs:3044-3049, 3130-3137, 4058-4064). Update replaces the old value rather than adding a second one (4420-4431). The installed memgrep shows both options in --help. The Rust test at cli.rs:7116-7142 covers write, update and find-claude-mem-ref (read, not run). The harvest skill (lines 150-163) requires the provenance in both branches and passes the flags. 9eac2966d is in v3.13.4. a23f7c26e (skill) and cf4f5b069 (spec) are on X only, not yet released. The other items on issue 363 are outside this card, and the issue stays open.

## Acceptance

- [x] Options on the write verbs: memory.rs:3045-3049 and 4058-4064
- [x] Passed from the harvest skill: skills/janitor-memory-harvest/SKILL.md lines 151-160
- [x] Test (read, not run): scripts/memgrep/tests/cli.rs:7116-7142, atom_provenance_flags_are_found_by_find_claude_mem_ref
