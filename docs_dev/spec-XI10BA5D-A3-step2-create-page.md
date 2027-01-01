# A3 step 2 — page CREATE-with-content path (TRDD-XI10BA5D)

Card: design/tasks/TRDD-20260923_224431+0200-XI10BA5D-memgrep-is-the-only-tool-allowed-to-create-or-edit-wikimem-p.md
READ THE CARD FIRST (its STATE block is authoritative). This implements the OTHER half of the card's release condition. One reviewed commit. A3 step 1 (replace-mem-topic) landed at HEAD — study it first; this step is its create-sibling.

## Owner requirement (from the card's release condition)

"no publish until memgrep has the whole-page replace verb and a page CREATE path for harvest, and the staged-copy contradiction is resolved in whichever shape wins; until then a published build would make every page-editing chore abstain."

The harvest chore (janitor-memory-harvest) needs to CREATE a new wikimem page with full content through the gate. Today only `new-mem-atom`-style scaffolding exists (create an empty/scaffold page, then edit atoms one by one). This step: create a page WITH its complete content in one gated call.

## What to build

Extend or sibling the A3 step-1 verb: `new-mem-topic` — create a page whose COMPLETE content is supplied by the caller, through the same gate.

- Check src/main.rs VERB_TABLE first: if a `new-mem-topic` verb already exists with scaffold semantics, ADD a content-carrying path to it (e.g. the same explicit content flags) rather than minting a second verb — one verb per operation; the scaffold path stays for backward use only if something calls it (grep the plugin's skills/agents for callers first; if nothing calls the scaffold path, REPLACE it — no backward-compat shims).
- Content channels: EXPLICIT only — `--content-file F` / `--content T` / `--content -` (stdin). Exactly the replace-mem-topic contract: no flag ⇒ refuse BEFORE reading stdin; `--content` + `--content-file` mutually exclusive; empty content refuses.
- Routing: ONE `pre_write::write_gated_with` call on the complete proposed bytes (same as replace-mem-topic; no prepare_batch_gated).
- Semantics: caller content IS the complete page (frontmatter included). NO verb-side preservation/regeneration/lmd-bump logic. Missing/stale lmd: is grandfathered-by-gate-design (pre_write.rs:598-601) — do not repair it.
- The page must NOT already exist: refuse if it does (that is replace-mem-topic's job; the refusal names both verbs so the caller can reroute). Check under the write lock (same scope lock the other verbs acquire).
- `--retire-atom` does NOT apply (nothing to retire on a create); do not add it.
- `--base-sha256` does NOT apply (no prior bytes); do not add it.
- `--hidden`: reindex_owning_scope visibility flag, same as replace-mem-topic.
- Output contract: first stdout line carries the new page identity (match replace-mem-topic's `<page>\t<result>` shape — sibling-consistent beats the fresh-id convention here since create also mints nothing canonical; state the choice in your report); sha256 + disclosure on stderr via post_commit_disclosure come free from write_gated_with.
- Refusals name ids/counts/paths only (no-leak contract).

## Tests (scripts/memgrep/tests/cli.rs)

1. Happy path: valid full-page create lands; stdout first token is the page identity; disk bytes == proposed bytes.
2. Refusal: page already exists -> refuses, names both verbs (create + replace), writes nothing.
3. Refusal: no content flag + piped stdin -> refuses (explicit-channel contract), no hang.
4. Refusal: control byte in proposed content -> refuses, writes nothing (A1 through the new path).
5. Refusal: proposed content carries a one-sided link to a nonexistent page -> refuses (introduced-link rule through create).
6. Refusal: empty content -> refuses.

## Constraints

- Work ONLY inside scripts/memgrep. NO git commands at all — the orchestrator commits.
- pre_write.rs must NOT be touched (same constraint as step 1; routing through the gate worked unchanged there).
- If the existing new-mem-topic scaffold verb shares internals you must refactor, keep the refactor inside memory.rs/mem_replace.rs-adjacent code and record it in the report.
- Verify: `cargo check` 0 warnings 0 errors (also `--tests`), then `cargo test` (unit + cli). Known flake: live daemon lock-window timeout can cascade PoisonErrors — rerun if seen; reproduces at HEAD.
- Report file: reports/board-drain/20260929-XI10BA5D-A3-step2-create-page.md — include: verb surface, whether you extended or replaced the scaffold path, what calls it now, test names + counts, any deviation.
