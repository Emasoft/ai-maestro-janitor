# Jev compaction — implementation spec (owner-approved 2026-09-22, "go a")

Owner's words, verbatim, are the requirements. Everything else here is the mapping to code.

> go a. and it must replace all compaction. handoff is a different thing, and only left to
> explicit requests. handoff-and-clear must never be called automatically. the compaction
> includes already the clear before injecting the compacted context with jev. when restarting,
> if the cache is stale/expired, it must clear and inject the jev compacted summary of the
> session. but beware of infinite loops or truncating other operations, like resuming after
> api error or model expired time limit window.

## Vocabulary (binding)

- **Jev compaction** — the ONLY automatic shrink the janitor performs: (1) decide, (2) type
  `/clear`, (3) in the new session's SessionStart, compose the **compacted context** of the
  old session from its on-disk transcript with Jev scoring, (4) inject it, (5) resume.
- **Compacted context** — the injected artifact: the fact record (in-flight TRDD STATE heads,
  open files, running agents — already produced without any model) + Jev-selected VERBATIM
  items of the old transcript + pointers for everything else. Never generated prose.
- **Handoff** — the model-authored artifact of `/janitor-handoff-and-clear` /
  `/janitor-write-handoff`. Manual only. No automatic path may type either skill.
- **`/compact`** — the harness's summarizer. The janitor never types it again.

## Facts the design rests on (measured 2026-09-22, reports/compaction-replacement/)

- Live probe: `POST https://openrouter.ai/api/alpha/decisions`, model `~typesafe/jev-latest`,
  `Authorization: Bearer $OPENROUTER_API_KEY`, body `{model, state, questions}` → HTTP 200 in
  0.41 s; response `{model, answers:{k:{type:"noul",noul:float}}, usage:{input_tokens,
  output_tokens, cost}, id, provider}`. `jev.py`'s parser tolerates the extra fields.
- `OPENROUTER_API_KEY` is exported; `TYPESAFE_API_KEY` is not.
- Current lanes (report 20260922_210525): `/clear` is typed FIRST; the cleared session's
  SessionStart spawns `scripts/summarize_previous_session.py`, which runs llm-ext against the
  old transcript (~10 min) and writes the keyed artifact via `handoff_files.write`; the
  SessionStart injection path assembles it with `external_clear.compose_handoff`; a hold-TTL
  expiry falls back to `compose_template_handoff`. `external_handoff_clear._run` prints
  `SUMMARY_DELEGATED` unconditionally. "No summary means no clear" is a superseded rule
  (TRDD-2F3I2P18, 2026-09-01) — stale comment at `scripts/lib/cold_cache_clear_task.py:139-140`.
- The automatic shrink chain `scripts/clear_trigger.py::spawn_shrink_chain` (595-667) fires
  three phases: write-handoff → externalized-compaction → resume. Phase 1 types
  `/janitor-write-handoff`. Owner: that must never happen automatically.
- `scripts/compact_trigger.py` (306 lines) types `/compact`; `dispatch._phase_proactive_idle_compact`
  (1890-2006) and `scripts/hooks/on-stop-proactive-compact.py` drive it. Owner: retire.
- Transcript JSONL: every `user`/`assistant`/`system` entry has `uuid` + `parentUuid`; user
  content is `str` | `list[text]` | `list[tool_result]`; a heartbeat fire is a user entry whose
  text starts with `[janitor-heartbeat]` (16.5% of user entries); hook context lives in
  `system` entries (`hookAdditionalContext`), not in user content; assistant blocks are
  `text|tool_use|thinking`.
- Hook scripts are stdlib-only PEP-723 (`#!/usr/bin/env -S uv run --script --quiet`, no
  `dependencies`). The scorer must therefore be its OWN PEP-723 script declaring `httpx>=0.27`
  and be called as a subprocess — the same shape the llm-ext subprocess has today. That also
  gives the daemon lane a CA bundle (httpx → certifi), cf. TRDD-X6I04SAO.
- `autoCompactEnabled` is TRUE in `~/.claude/settings.json` (memory atom saying false is stale
  and must get a dated correction). `BASH_MAX_OUTPUT_LENGTH=2000`.
- jevctx: `JevClient` protocol = one method `ask(state, questions) -> dict[str, Answer]`
  (`types.py:359-363`); `BudgetPlanner` chunks under 57.6k/28.8k tokens; `scorer.score_items`
  fans batches out; fail-open scores 1.0 on scorer failure (`scorer.py:1-8`); `Noul` only.

## Cards (one TRDD each unless noted; implement in this order, commit after each)

### Card 1 — trigger and loop guards (continues TRDD-L32WC0H7; read its STATE block first)

1. `external_clear.should_clear_externally` / the cache-expiry watcher: an UNMEASURABLE context
   never satisfies the min-context gate (today it skips the 300k minimum).
2. Every clear decision (fire or decline) logs the context-token reading it used, or
   `context=unmeasurable`.
3. `cold_cache_compact.should_clear_when_long_idle`: add a min-context-tokens gate (reuse the
   existing `*_MIN_CONTEXT_TOKENS` option pattern).
4. `terminal_trigger` iTerm path: on an osascript timeout log the 1-min load average and retry
   ONCE targeting the recorded session/window id directly instead of enumerating windows.
5. **Recovery guard:** no Jev compaction fires while a rate-limit / API-error / compact resume
   is pending or was consumed less than N seconds ago (the flags `dispatch._phase_compact_resume`,
   `_phase_clear_resume` and the rate-limit-cleared cue consume; find their state files and
   gate on them). Owner: "beware of ... truncating other operations, like resuming after api
   error or model expired time limit window".
6. **Loop guard:** SessionStart with `source` in {`clear`, `compact`} never evaluates cache
   staleness (already excluded via `RESUME_SOURCES` — add a test that pins it); a failed
   compaction attempt records `evaluated`, never `fired`, so it neither burns a cooldown nor
   retries hot; a hard cap of one automatic Jev compaction per session per
   `CLEAR_COOLDOWN` window, whatever the trigger.
7. Re-check thresholds tuned while `autoCompactEnabled` was believed false; log the harness
   setting at decision time.

### Card 2 — vendored jevctx + OpenRouter provider + scorer CLI

- Vendor `jevctx/` from https://github.com/Waxmell114514/jev-compaction at commit
  `6d33376a759b95dc53b2169eed2cad32842036ca` into `scripts/lib/jevctx/` verbatim (MIT; keep
  LICENSE as `scripts/lib/jevctx/LICENSE`; record sha + date in `scripts/lib/jevctx/VENDORED.md`).
  Do not run its tools/ or docs/. Copy its tests into `tests/jevctx/` only if they pass under
  the project's pytest unchanged; otherwise leave them out and say so.
- `scripts/lib/jevctx/openrouter.py`: `class OpenRouterJevClient` implementing `JevClient`:
  base URL `https://openrouter.ai/api/alpha`, path `/decisions`, model `~typesafe/jev-latest`,
  key from `OPENROUTER_API_KEY` (constructor arg overrides; missing → `JevAuthError`), same
  `RetryPolicy`, `RateLimiter`, `check_request_budget`, `parse_answer` as `HttpJevClient`;
  additionally read `usage.cost` into the usage record.
- Provider selection: `CLAUDE_PLUGIN_OPTION_JEV_PROVIDER` ∈ {`openrouter`, `typesafe`},
  default `openrouter`. No inference from which keys exist. Missing key for the selected
  provider is an ERROR (arm time and compaction time), surfaced as a heartbeat drift line.
- `scripts/jev_compact.py` — PEP-723 script, `dependencies = ["httpx>=0.27"]`, sub-commands:
  - `probe` — one Noul question; exit 0 on a parsed float, non-zero with the reason otherwise.
    `arm_prepare.py` calls it when the provider is enabled; a failure is printed and blocks
    nothing except Jev compaction itself.
  - `compact --transcript P --out F [--digest-tokens 4000] [--budget-tokens 8000]` — see card 3.
  - `expand --transcript P ID` — prints the original bytes of item `ID` (`<uuid>:<n>`).
- Tests (real, no mocks of the network unless nothing else is possible — a `FakeJevClient`
  from `jevctx.testing` counts as the library's own test double): provider selection,
  missing-key error, request body shape against the live-probe fixture recorded in
  reports/compaction-replacement/20260922_210008 (as a static fixture), `expand` round-trip.

### Card 3 — the compacted context replaces the llm-ext summary

- Items from the OLD transcript: human-typed user messages (skip `[janitor-heartbeat]` fires
  and `isMeta`/hook entries), assistant `text` blocks (not `thinking`), and tool results EACH
  PAIRED with the `tool_use` input that produced them (name + input, truncated to 300 chars).
  Item id = `<entry uuid>:<block index>`; ids are stable across re-runs.
- Digest: last three human messages (any age) + the first 30 lines of each in-flight TRDD
  STATE block; cap 4,000 tokens. If there is no human message at all → digest = STATE heads
  only; if neither exists → no compaction (decline with a logged reason).
- Two Noul questions per item, keep if EITHER passes: (a) jev's `RETRIEVE_QUESTION` (relevant
  to the task right now); (b) "Is this a decision, constraint, correction or instruction the
  user stated, that later work must obey?" Thresholds: 0.5 for (a), 0.5 for (b) — options
  `CLAUDE_PLUGIN_OPTION_JEV_RELEVANCE_THRESHOLD` / `..._DECISION_THRESHOLD`.
- Oversized single item (jev marks `oversized`) → never inlined; pointer + first 20 lines.
- Output file (the compacted context): header with the old transcript path ONCE, the
  session key, the digest used, cost/tokens from `usage`; then the fact record (unchanged
  producer: `pre-compact-handoff.py`'s `_build_continuity_record` or the SessionStart
  scriptable-facts — reuse, do not duplicate); then kept items VERBATIM in chronological
  order up to `CLAUDE_PLUGIN_OPTION_JEV_COMPACT_BUDGET_TOKENS` (default 8000; when over
  budget drop lowest-scoring first, oldest among equals); then pointers for everything else:
  `[[elided id=<uuid>:<n> tokens=<t> "<first line ≤80 chars>"]]`. Pointers NEVER carry a
  path — the model must not be handed something it could `Read` (a transcript is 24–258 MB).
- Injection: the existing SessionStart injection path injects this file instead of the
  llm-ext text; one fixed trailing line tells the model: `pointers expand with:
  uv run --script "$CLAUDE_PLUGIN_ROOT/scripts/jev_compact.py" expand --transcript <path> <id>`
  where the path comes from the header. A short skill `janitor-expand` documents the same.
- Composition point: `scripts/summarize_previous_session.py` calls `jev_compact.py compact`
  as a subprocess instead of `summarize_with_retry`. Expected wall time: seconds.
- Failure: scorer failure after jev's own retries → NO compacted context written, the
  fact-record-only template is injected (that is today's hold-expiry behaviour), and a
  heartbeat drift line names the failure. Nothing retries hot; the attempt records
  `evaluated`. Superseded 2026-09-23 by owner directive: after up to 5 minutes of Jev
  retries, fall back to llm-ext compaction (design pending on TRDD-RAEGS1D5).
- Concurrency: no lock on the automatic Jev lane (owner decision 2026-09-23: the
  compaction only reads the closed session's transcript). The manual llm-ext lane keeps
  its existing fleet lease unchanged.
- Delete, one version of the code (tree committed before each deletion step, RULE 0):
  `resolve_llm_ext`, `run_llm_ext_summary`, `attempt_llm_ext_summary`, `summarize_with_retry`
  in `scripts/lib/external_clear.py`; `tests/test_external_clear_llm_ext.py`,
  `tests/test_external_clear_retry.py`, `tests/test_external_clear_refusal_guard.py`
  (54 tests) — replaced by tests of item extraction, digest, budget ordering, pointer format,
  expand round-trip, and the failure path. `compose_handoff` is REWRITTEN to assemble the
  compacted context (callers: SessionStart injection, `compose_agent_handoff.py`,
  `summarize_previous_session.py`). Sweep prose too: skills, rules, README, hooks.json
  comments for `llm-ext`/`llm_ext` in the automatic lane (the manual `/janitor-write-handoff`
  skill keeps llm-ext if it still wants it — it is the owner's manual tool).
- Naming: user-facing strings and log lines of the AUTOMATIC lane say "compacted context" /
  "Jev compaction", not "handoff". Storage module `handoff_files.py` may keep its name
  (renaming it touches 6 modules for no behaviour change) — record that choice in the TRDD.

### Card 4 — all janitor compaction is Jev compaction

- Remove `scripts/compact_trigger.py`, `tests/test_compact_trigger.py`, the
  `_phase_proactive_idle_compact` `/compact` path in `dispatch.py` and
  `scripts/hooks/on-stop-proactive-compact.py`'s `/compact` firing: each becomes a Jev
  compaction decision (clear + compacted context) under the SAME gates as card 1, or is
  deleted if redundant with the idle-clear phase (prefer delete; say which).
- `clear_trigger.spawn_shrink_chain`: drop the write-handoff phase; the chain is
  `/clear` → (SessionStart composes + injects) → resume. Grep every place that types
  `/janitor-write-handoff` or `/janitor-handoff-and-clear` and prove none is automatic.
- `/janitor-compact-context` becomes "Jev-compact this session now" (clear + inject);
  `--handoff` flag removed (handoff is manual and separate). `/janitor-externalized-compaction`
  is the same operation — merge into one skill, delete the other.
- On restart: SessionStart `source` ∈ {`startup`, `resume`} with a stale/expired cache →
  Jev compaction (this is the existing on-resume lane with `should_clear_on_resume`; keep,
  under card 1's guards).
- The harness's own auto-compact (`autoCompactEnabled: true`) is the owner's setting; the
  janitor does not change it. Note it in the TRDD.

### Card 5 — TRDD and memory bookkeeping (a worker with trddgrep / memgrep, not by hand)

- Mint: parent `Jev compaction replaces the janitor's automatic compaction` (card 3+4) with
  NPT card 2; card 1 continues TRDD-L32WC0H7 (re-read its STATE, append). Re-read
  TRDD-PH8SAQKS ("do not type a forced compact when harness auto-compact is about to fire")
  — card 4 supersedes it if the janitor no longer types `/compact`; move it accordingly.
  `relevant-rules:` where PRRD rules apply.
- Memory: dated correction on the atom claiming `autoCompactEnabled` false (ATOM-Q656-7J9E);
  new component page for Jev compaction once card 3 lands, wired into the compaction-floor-gate
  hub. Via memgrep verbs only.

## Out of scope (own proposals later)

- The Bash door gate (`PreToolUse updatedInput` rewrite) — Bash output is already capped at
  2,000 bytes here; needs a spike on hook stacking first.
- Read-output filtering — no hook can do it.

## Gates before "done" on every card

`uv run pytest` (full), `uv run ruff check scripts tests`, `uv run mypy scripts/
--ignore-missing-imports`, `uvx --with pyright pyright`; `tldr impact` on every changed
symbol; prose sweep with `grep -rn` for removed names over skills/ rules/ hooks/ README.
Reports to `reports/compaction-replacement/`. Workers never commit; the orchestrator stages
by name and commits per card with the WHY in the message.
