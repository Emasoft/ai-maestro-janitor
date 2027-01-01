# A3 step 1 — whole-page replace verb (TRDD-XI10BA5D)

Card: design/tasks/TRDD-20260923_224431+0200-XI10BA5D-memgrep-is-the-only-tool-allowed-to-create-or-edit-wikimem-p.md
READ THE CARD FIRST (its STATE block is authoritative). This spec implements ONE step of the card's Implementation plan. One reviewed commit; do not start A3 step 2 (create-with-content) or A4.

## Owner requirement (verbatim, from the card)

"even if the whole wikimem is going to be rewritten, and the agent passes the whole content of the wikimem as a parameter to the memgrep, the memgrep guarantees that the content will be linted, fixed if possible, formatted correctly, verified against the mandatory rule of 10 key-phrases minimum per atom, and all specs checked and verified, or it will block the edit and return error."

Release condition on the card: "no publish until memgrep has the whole-page replace verb and a page CREATE path for harvest". This spec delivers the FIRST of the two only.

## What to build

A new CLI verb, `replace-mem-page` (name follows the existing verb family: merge-mem-topic, split-mem-topic, reference-mem-topic; confirm the exact family prefix in src/main.rs before naming — match it).

Semantics: the caller supplies the COMPLETE new content of one existing page; the verb runs the full write gate and replaces the page's bytes atomically, or refuses naming every violation.

- Input: `--page <path-or-name>` (resolve through the same page-resolution the other verbs use) and the new content via `--content-file <path>` or `--content -` (stdin). EXPLICIT channels only — this is the stdin contract just fixed in e6b42169 for update-mem-atom: stdin is NEVER implicitly the content; without a content flag, refuse.
- The proposed bytes go through the SAME gate every other write uses: prepare/commit via write_gated_with (or prepare_batch_gated for the single-page batch — match how single-page verbs currently gate; update-mem-topic is the closest model).
- Gate rules that must hold on the proposed page (already implemented — do NOT reimplement, route through them): control bytes (A1), lint + spec validation incl. 10-key-phrases-per-atom, the id-set rule (ID PERSISTENCE: an id on disk that vanishes from the proposed bytes refuses unless the caller declares it in retired ids), introduced-one-sided-link refusal (step 6), cross-page dup-id refusal (GD24IL7O part a, landed e559e25c).
- RETIRED IDS: whole-page replace legitimately re-mints atom ids (a rewrite may dissolve atoms). Accept a repeatable `--retire-atom <id>` flag; retired ids are excluded from the ID-PERSISTENCE check (this mirrors the existing retired_ids GatePolicy data — see how the batch verbs declare it).
- Gate rule DEFAULT (recorded on the card, pending owner): refuse any ERROR in the RESULT. Introduced-defect semantics are what the gate already implements (refuse defects the write itself introduces; pre-existing defects do not block). Do not change this balance — the card holds it as a recorded default awaiting the owner.
- On refusal: write NOTHING, exit non-zero, name every violation (ids/counts/paths only — the no-leak contract).
- On success: replace the page atomically (the existing atomic_write path), print the new id line on STDOUT FIRST (the verbs' first stdout line is a fresh id — do not break the first-token parsers), then the standard stderr sha256/disclosure lines come free via write_gated_with.

## Tests (scripts/memgrep/tests/cli.rs)

1. Happy path: valid full-page replacement lands; stdout first token is the id; disk bytes match.
2. Refusal: proposed page drops an existing atom id without --retire-atom -> refuses, names the id, writes nothing (regression: the ID-PERSISTENCE rule fires through the new verb).
3. Retired id: same refusal case WITH --retire-atom -> lands.
4. Refusal: proposed page introduces a one-sided link -> refuses naming both pages + the verb (step-6 rule fires through the new verb).
5. Refusal: no content flag + piped stdin -> refuses (explicit-channel contract).
6. Control byte in proposed content -> refuses, writes nothing (A1 rule fires through the new verb).

## Constraints

- Work ONLY inside scripts/memgrep. NO git commands at all (no commit, no stash, no add) — the orchestrator commits.
- Do not modify pre_write.rs gate logic unless routing proves impossible; if you believe a gate change is required, STOP that piece, land the rest, and record the need in your report.
- Verify: `cargo check` 0 warnings 0 errors (also `--tests`), then `cargo test` (unit + cli). Known pre-existing flake: the live janitor daemon can hold the USER memory-maint lock and a lock-window timeout test can lose its race, cascading PoisonErrors — if you see that pattern, rerun; it reproduces at HEAD.
- Report file (gitignored) : reports/board-drain/20260929-XI10BA5D-A3-step1-replace-page.md — include: what landed, the verb's exact CLI surface, test names + counts, any gate-routing deviation, any pre-existing failure you left alone.
