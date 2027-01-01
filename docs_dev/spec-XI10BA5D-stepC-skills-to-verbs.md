# Spec — XI10BA5D step C: skills move to verbs

TRDD-XI10BA5D (`design/tasks/TRDD-20260923_224431+0200-XI10BA5D-memgrep-is-the-only-tool-allowed-to-create-or-edit-wikimem-p.md`), step C per the Implementation plan: "C skills move to verbs". Owner directive (verbatim, card line 32): "no other tool must be allowed to edit except memgrep."

## Scope — SKILL/agent TEXT ONLY, one reviewed commit

Edit the instruction text of the memory-chore skills + the subconscious-agent definition so no skill tells an agent to hand-edit a transaction staged copy or use the Edit/Write tool on a wikimem page. **Do NOT touch scripts** (`memory_txn_cli.py`, `memory_txn.py`, `scripts/hooks/`), do NOT touch memgrep source, do NOT edit wikimem pages. Worker forbidden from git (no add/commit/push; the orchestrator commits).

Surface (exact, from `reports/memgrep-sole-writer/20260929_141219+0200-stepC-surface-survey.md` — READ IT for line numbers):

| File | Change |
|---|---|
| skills/janitor-memory-repair/SKILL.md | iron rule 2 + EXECUTE block + retry: whole-page malformed-fix flow becomes `replace-mem-topic --page P --content-file F [--base-sha256 H]`. Keep the L135-149 pre-transaction verb fixes as-is. |
| skills/janitor-memory-atomize/SKILL.md | iron rule 3 + EXECUTE: marker insertion → build the complete marked page → `replace-mem-topic`. |
| skills/janitor-memory-harvest/SKILL.md | CREATE branch: `new-mem-topic --content-file F` (refuses existing page); UPDATE branch: `replace-mem-topic`. Delete/rewrite the L158-162 capability-gap note (the gap it names is closed). |
| skills/janitor-memory-retro-lesson/SKILL.md | Step 2c (staged pointer completion) is DELETION CANDIDATE, not a given: commit 4a2082a7 made `update-mem-atom --lesson --supersedes --retire-atom` stamp `superseded-by` itself, BUT the card's A4 note (card line 94) records `--supersedes` accepts only a body-atom id, so a wrong LESSON may still not be retireable. The worker must VERIFY against the landed code (grep scripts/memgrep/src/ for the --retire-atom + --supersedes lesson path) whether 2b covers what 2c does; where it does, delete 2c; where it does not, REPLACE 2c's staged-copy mechanics with an explicit gap/ABSTAIN note (never silently delete the only documented path). |
| skills/janitor-memory-conflict/SKILL.md | Stage 4: BOTH verdicts (DEMOTE and DELETE) route through `merge-mem-topic` — it folds the retired page's fact + every `[^N]` lesson into the survivor and tombstones the source ("even a DELETE loses no knowledge", the skill's own iron rule 1); DEMOTE vs DELETE differs only in the `[^N]` framing text. NEVER a bare `delete-mem-topic` — it retires to .trashcan/ with no fold and would lose the lessons. Drop the edit-staged retry mechanics. |
| skills/janitor-memory-consolidate/references/merge-protocol.md | staged-copy contract sections → batch `merge` verb + holder redirects via `reference-mem-topic`/`replace-mem-topic`; keep the holder-first ordering rule; keep TOC complete. |
| skills/janitor-memory-split/SKILL.md (+ references/split-plan-details.md) | begin/edit-staging/commit → batch `split` verbs; drop staged-plan retry mechanics. |
| skills/janitor-memory-relocate/SKILL.md | staged `[[link]]` append → `reference-mem-topic`. |
| agents/janitor-memory-subconscious-agent.md | THREE blocks, all of them: rule 2 (L50-54, txn-core staged copies), rule 10 (L74-79, Edit/Write-for-staging-copies allowance), AND the transaction-discipline executable block (L82-94: resume → begin → "edit ONLY staging copies" → commit, plus the fix-the-STAGED-copy ≤3 retry). All staged-copy allowances removed — all wikimem page writes go through memgrep verbs; Edit/Write only for reports/state/scratch, never a wikimem page. |

## Constraints

1. **Single-page vs multi-page preserved.** Single-page chores call one gated verb on the live page (no transaction). Multi-page chores (consolidate, conflict, split) use the batch verbs — `merge-mem-topic`/`merge-mem-atom`, `split-mem-topic`/`split-mem-atom`, `delete-mem-atom` — which prepare the whole batch before any commit.
2. **Token caps.** Every edited SKILL.md must stay ≤5000 tokens by the tests/test_rules_installer.py counter (strip frontmatter, o200k_base × 1.3, ceil). Current: repair 4930, atomize 4948, harvest 4942, conflict 4365, consolidate-SKILL 4306, split ~uncapped-known, relocate small. Verb instructions are SHORTER than the staged-copy mechanics — shrink is expected; verify after edit and move overflow to the file's references/ if needed (TOC rules: any new heading in a reference .md linked from SKILL.md needs its complete heading TOC in SKILL.md in the same edit).
3. **Verb-missing abstention (version skew).** memgrep on PATH may be stale and lack the new verbs. Reuse the ABSTAIN pattern: run the verb; on unknown-command/usage refusal, ABSTAIN and report the gap (page + operation) — never fall back to the txn core or Edit/Write. Add one line per edited skill; do not build a per-verb discovery harness.
4. **The txn core stays as machinery.** No skill instructs opening a transaction or editing a staged copy any more, but the script, journal and resume/abort machinery remain (their deletion is a later, separate owner call — card Implementation plan tail). The `editor_enabled` preflight gates (harvest SKILL.md ~L39, repair ~L40-41) gated a transaction step C removes: DROP them from the landing instructions (a gate that gates nothing misleads), keeping a one-line mention only where a skill still references resuming an in-flight txn left by an OLD plugin version.
5. **Write-verb contract facts to state correctly** (from the landed code, do not invent): `replace-mem-topic` = caller's bytes ARE the complete page incl. frontmatter (no verb-side preservation/regeneration), CAS via `--base-sha256`, refuses a page that doesn't exist; `new-mem-topic` content mode = CREATE only, refuses an existing page naming both verbs; both take `--content-file F`, `--content -` (stdin), `--content T`; refusals name violations content-free. **stdout contracts differ per verb — state per verb or not at all**: `replace-mem-topic` first stdout line is `<page>\treplaced (whole page)`; `new-mem-topic` prints `wrote <rel>`; only add-atom/add-lesson mint a fresh id. sha256 + disclosure on stderr (all gated verbs). `merge-mem-topic` folds facts+lessons into the survivor, wires the reciprocal See-also (LINK LAW), TOMBSTONES the source — verify the tombstone end-state in scripts/memgrep/src/main.rs before describing it in skill text (tombstone-remains vs .trashcan-retire decides the conflict skill's retire-step wording). Batch verbs refuse an introduced one-sided link.
6. **Do not renumber/rename sections wholesale** — surgical replacement of the staged-copy instructions; keep the skills' existing structure, thresholds and ABSTAIN lines.
7. Ruff/mypy/pyright are not touched by markdown-only edits; the landing gate is `uv run pytest tests/test_rules_installer.py` (token caps + shape) plus a repo grep proving no residual staged-copy instruction: `grep -rn "staged copy\|STAGED\|edit only.*staging\|Edit ONLY" skills/ agents/` (expected: only benign historical/contextual hits — list and justify each). Landing watch for the orchestrator: pin the merge-mem-topic tombstone end-state from source before the conflict skill's wording is accepted.

## Amendment provenance

Spec review fork 2026-09-29: REOPEN, discharged — REOPEN-1 (conflict DELETE verdict → bare delete loses the lesson fold; both verdicts → merge-mem-topic) fixed in the conflict table row; CURE-1 (agent-file transaction-discipline block L82-94 added to scope) in the agent row; CURE-2 (retro-lesson 2c deletion verified against the landed --retire-atom lesson path first) in the retro-lesson row; CURE-3 (stdout contract per-verb, not universal fresh-id) in constraint 5; NOTE-1 (editor_enabled gates dropped, not left gating nothing) in constraint 4; NOTE-3 (pin tombstone end-state at landing) in constraint 7.

## Required tests (worker runs, main re-verifies)

1. `uv run pytest tests/test_rules_installer.py` — all green, every edited SKILL.md under cap.
2. The residual grep from constraint 7 — every remaining hit justified in the report.
3. `grep -rn "replace-mem-topic\|new-mem-topic\|merge-mem-topic\|split-mem-topic\|reference-mem-topic" skills/ agents/` — each new verb mention sits in a skill that explains its refusal/ABSTAIN path.

## Report

Write the full change list (file → what changed → token before/after) to `reports/memgrep-sole-writer/<ts>-stepC-landing.md`. Return only: DONE/FAILED + one line + report path.
