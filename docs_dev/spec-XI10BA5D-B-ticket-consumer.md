# SPEC — TRDD-XI10BA5D step B: the ticket consumer (lint findings → janitor tickets)

Date: 2026-09-29 · Spec only, no production code in this file.

## DISPATCH AMENDMENTS (spec-review fork 2026-09-29 — BINDING, override the body where they conflict)

- **A1 (HIGH — fixing mode).** The body's claim that the detector runs in fixing mode "per the
  owner's data-integrity ruling" is WRONG: the lint-fix question is a recorded owner default
  (card, "Owner questions asked 2026-09-23", item 3 — unanswered, recommended default adopted).
  The four-letters verdicts did NOT cover lint mode. Therefore: (a) the worker verifies in the
  detector source which mode actually runs today and preserves it; (b) the landing record pins
  the mode and cites the owner-default status, never calling it ratified; (c) tickets are filed
  from the findings of the FINAL lint pass over the POST-fix bytes — never the pre-fix report —
  so an auto-fix between passes cannot produce a phantom ticket.
- **A2 (MEDIUM — dedupe-key migration).** The new key orphans existing open MEMCORP-001
  tickets (old keys never match; first post-landing fire re-opens one ticket per still-open
  finding). ACCEPTED with recording: the landing note states the expected transient duplicate
  burst and its self-healing (each duplicate dedupes from its first re-raise); no migration.
- **A3 (MEDIUM — WARN filter scope).** The ERROR-only filter of req 3 stays for MEMCORP-001.
  MEMCORP-002 collects EXACTLY `atom-oversized-critical` and no other WARN. Never relax the
  filter beyond those two paths.
- **A4 (MEDIUM — Rust tests mandatory).** Three Rust CLI tests ship with the step: threshold
  boundary (`> 2x` fires; exactly 2x does NOT), env derivation (`MEMGREP_ATOM_MAX_CHARS`
  drives the threshold), anchor mapping (`page-no-ocd` → `field:ocd`; an `atom-*` code → the
  atom id).
- **A5 (MEDIUM — test isolation).** The USER-scope claim test MUST override
  `global_state.global_state_dir()` (env var or injected parameter — whichever the module
  exposes) to a tmpdir; never touch the real machine state dir (incident class:
  janitor-keepalive-test-isolation-fsevents).
- **A6 (LOW — wire format).** Before landing, grep-sweep ALL lint-stdout consumers (incl. the
  retained Python grep consumers) for ⟦⟧ interactions; anchors stay OFF drift lines (finding
  lines and ticket bodies only).
- **A7 (LOW — line numbers).** All line citations in this spec are pre-drift: the worker
  re-locates every site by SYMBOL (`cmd_lint_cli`, `WRITE_GATE_GRANDFATHERED_CODES`,
  `write_gate_floors`, `_file_tickets`, `_held`, `open_ticket`) and never trusts a line number.
- **A8 (LOW — WARN→ticket authority).** Ticketing the 2x-size WARN needs no new ratification:
  the owner's verbatim 2026-09-23 rule is "warn but also open a ticket with the janitor to
  lazily refactor the atom into 2 atoms" — quote this in the MEMCORP-002 comment.
- **A9 (LOW — claim semantics).** The machine-wide claim key equals the dedupe triple
  (scope+page+code+anchor). A dead claim-holding project leaves the finding unticketed by
  others until TTL expiry (accepted ceiling, name it in the landing note). Claims fail open:
  a vanished claim file can yield one cross-project duplicate (accepted).
- **A10 (NIT — commit message).** The commit message carries BOTH the feature and the
  Violation struct-ification debt discharge ("discharges the card's recorded tuple-index
  named-field-access debt") so blame lands correctly. The struct conversion is IN scope (every
  push site is touched anyway); fallback to the 6-tuple only if it would touch files beyond
  memory.rs/pre_write.rs destructuring.

## Context

The janitor's memgrep CLI is becoming the sole writer of wikimem pages (TRDD-XI10BA5D). Steps
A1–A3 + C are done: the strict write gate refuses ERROR-tier findings at write time
(`write_gate_blocks`, `scripts/memgrep/src/memory.rs:7599`), and lint output lines already exist
in a fixed machine-parseable shape. Step B is the TICKET CONSUMER: findings that need human or
janitor attention become janitor support tickets (`T-XXXXXXXX`), so the grandfathered ERROR
classes stay visible instead of eroding silently.

## Requirements restated, with evidence found

**1. Lint output gains a TRAILING ANCHOR FIELD on each finding line.** The consumer regexes were
read; all tolerate trailing text, with one placement constraint:

- `scripts/hooks/post-edit-wikimem-lint.py:94` — `error_findings` keeps lines via
  `ln.startswith("ERROR ")` (prefix match). Trailing content irrelevant. ✓
- `scripts/lib/memory_content_precheck.py:171` — `_OVERSIZED_ATOM_RE` = `^\S+\s+(?P<path>.+?):(?P<line>\d+)\s+\[atom-oversized\]`,
  used with `.match()` and no end anchor. Trailing content ignored. ✓
- `scripts/lib/memory_content_precheck.py:1378` — `_ENRICH_FINDING_RE`, same shape, `.match()`,
  no end anchor. ✓
- `scripts/lib/memory_content_precheck.py:1391-1393` — `_RELOCATE_LESSON_RE` requires
  `]` + `\s+—\s+page-level lesson…` IMMEDIATELY after the code token. An anchor between `]` and
  `—` would break it. ⇒ **The anchor MUST be trailing, at end of line — never between the code
  token and the em-dash message.**
- `scripts/lib/memory_content_precheck.py:1396` — `_RELOCATE_INERT_RE` has `.*` before its fixed
  tail (`INSIDE a code span`); a trailing anchor after the tail matches. ✓
- `scripts/wikimem_syntax_lint.py:46-49` — `_LINE_RE` ends with `(?P<msg>.*)$`; a trailing token
  is swallowed into `msg`. Tolerated; step B extends this regex to EXTRACT the anchor (below).
- `scripts/dispatch.py:643-658` — `_URGENT_LINE_RE` / `_NEGATED_SEVERITY_RE` act on the stderr
  SUMMARY line (`memgrep lint: N finding(s), …`), not on finding lines. Unaffected. The anchor
  goes on stdout finding lines only; the summary stays unchanged.

Producer site: `scripts/memgrep/src/memory.rs:5928` prints `SEV path:line [code] — msg`
(`cmd_lint_cli`). The anchor must be appended there. The `Violation` tuple is
`(Severity, String, usize, String, &'static str)` (`memory.rs:6006`) and carries no anchor, so
the push sites must supply one. RECOMMENDED: convert `Violation` from a tuple to a named struct
`{ sev, path, line, msg, code, anchor }` in the same pass — every push site is touched either
way, and the card's RECORDED DEBTS already flags "write_gate_blocks v.4 tuple-index
named-field-access debt" as one layer from production; this discharges it. Fallback: a 6-tuple
with `anchor: String` last, if the struct conversion turns out to touch files beyond
`memory.rs`/`pre_write.rs` destructuring.

Anchor value grammar (stable identities only — never a line number):
`atom:<id>` | `lesson:<id>` | `field:<name>` | `page` | `link:<rel-from>::<target>`.
Wire format, trailing and only when non-empty: ` ⟦anchor:<value>⟧` (U+27E6/U+27E7 — no collision
with `[janitor-…]` marker shapes that `state.sanitize_for_drift_line` defangs).
Per-code mapping: page-* frontmatter codes → `field:ocd|lmd|description|notes-section`;
`atom-*` → the atom's id; `lesson-*` → the lesson's `id:`; `atom-dup-id` → `atom:<id>` (one
ticket for the collision); cross-page `link-one-sided` → the edge.

**2. Dispatch is already bounded — verify, do not re-implement.** VERIFIED:
`scripts/lib/tickets.py:243` — `slots = min(per_fire, budget_left, max(0, per_fire - inflight))`
inside `select_due`; the scheduler `scripts/detectors/ticket-dispatch.py:104-136` reads
`TICKETS_PER_HEARTBEAT` (default 2) and `TICKETS_PER_DAY` (default 20) and marks due tickets
`dispatched` under the machine-wide flock. **OPENING is uncapped** (owner's no-cap rule):
`open_ticket` (`tickets.py:453-518`) has no count limit. 50 findings → 50 tickets opened; they
drain through dispatch at the existing bounds. Nothing in step B touches these numbers.

**3. INFO-severity findings are NEVER ticketed.** The existing detector already filters
`f.sev == "ERROR"` (`scripts/detectors/wikimem-syntax.py:110-111`). Preserve. Note the tension
with req B-also: `atom-oversized` is INFO by janitor#200 (`memory.rs:7376`), so the size rule
needs a NEW WARN-tier check (below), it cannot reuse the INFO finding.

**4. Held pages EXCLUDED from ticketing.** Mechanism exists today:
`scripts/detectors/wikimem-syntax.py:192` `_HELD_PAGE_MARKERS = ("agentlenspro", "ghbook")`,
applied by `_held()` (`:195-197`, lowercase substring match on the page path) inside
`_file_tickets` (`:212`). Step B reuses it unchanged and ADDS it to the new split-ticket path
too. Owner-told-before-publish item (card release condition): the hold is honored by path
marker; say so in the release note.

**5. NOTE-2 carried in the dispatch prompt (verbatim from the card's 2026-09-28 NOTEs record):**
"the 8-code grandfather set is enforcement-invisible until step B's ticket plumbing lands —
grandfathering is NOT cost-free; without tickets those ERROR classes erode silently."
The exact grandfather set, `scripts/memgrep/src/memory.rs:7628-7637`
(`WRITE_GATE_GRANDFATHERED_CODES`): `page-no-ocd`, `page-no-lmd`, `page-no-description`,
`page-no-notes-section`, `page-description-too-few-phrases`, `atom-keywords-too-few`,
`publish-globally-not-symlinked`, `publish-globally-conflict`. These are exactly the ERROR
classes that land on disk without refusing a write — the classes step B tickets. (The gate
floors, `memory.rs:7604-7621`, refuse before landing; **a refusal opens NO ticket** — content
never landed, `pre_write.rs`'s refusal lines need no anchor.)

**6. Ticket bodies carry page id, rule code and anchor — NEVER page text.** Existing ticket
shape already complies: `_file_tickets` passes `where=f"{path}:{line}"` and
`found=f"rule {f.code} at {f.path}:{f.line}"` — path + code + line only. Step B adds the anchor
and keeps the line only in the human-facing `where` (the comment at `wikimem-syntax.py:204-209`
already documents why the line must NOT be in the dedupe key). `open_ticket` sanitizes all free
text through `_clean`/`sanitize_for_drift_line` (`tickets.py:148-158`).

**7. Dedupe.** `tickets.py:482-489`: an existing non-terminal ticket with the same
`dedupe_key` gets `seen_count += 1`, no second ticket; the refusal index
(`tickets.py:491-501`, `evidence_fingerprint` at `:296-311`) suppresses re-filing a finding
proven `invalid` while its evidence is unchanged. Key = page + rule code + stable anchor.
**Post-publish refinement (explicitly deferred):** the "closed as needs-a-new-verb re-opens
when memgrep gains it" semantics. The existing dedupe suffices for publish: while the finding
persists on disk the detector re-raises and dedupe suppresses duplicates; when the verb lands
and the page is fixed the finding disappears and nothing re-raises. Auto-reopen would only add
convenience, and needs its own verb-name registry — later card.

## Chosen trigger architecture

**Extend the existing `wikimem-syntax` detector — no new detector, no new cadence.**
Registered at `scripts/dispatch.py:417` (`("wikimem-syntax", 3600, …)`), already classified
advisory + other-actor (`:611-633`, `:697-699`), already runs `memgrep lint` over the three
scope roots via `wikimem_syntax_lint.run_lint()` (fixing mode, per the owner's data-integrity
ruling, `wikimem-syntax.py:87-111`), already files MEMCORP-001 tickets for ERROR findings with
held-page exclusion, and already has per-set content-hash dedupe for its drift line. Step B is
four deltas to this one file plus its feed:

1. **Rust — anchor emission** (`memory.rs`): struct-ify or 6-tuple-ify `Violation`; every push
   site sets `anchor` (empty for genuinely page-level findings); `cmd_lint_cli` prints
   ` ⟦anchor:<value>⟧` at end of line when non-empty. `pre_write.rs:50` refusal lines reuse the
   shape but stay anchor-free (no tickets from refusals). Version skew: an older binary prints
   no token; `Finding.anchor` parses empty and keys degrade to today's behavior — graceful.
2. **Rust — new WARN check** `atom-oversized-critical` in `lint_page_text`: fires when
   `body_chars > 2 * atom_max_chars()` (derived from the same env `MEMGREP_ATOM_MAX_CHARS`,
   default 3000, so the two cannot drift — card threshold rationale). Anchor `atom:<id>`.
   The existing INFO `atom-oversized` at >1x budget is untouched (janitor#200 stands).
3. **Python — feed** (`wikimem_syntax_lint.py`): extend `_LINE_RE` with an optional trailing
   group `(?:\s+⟦anchor:(?P<anchor>[^⟧]+)⟧)?$`; `Finding` gains `anchor: str = ""`.
4. **Python — detector** (`wikimem-syntax.py`):
   - `_file_tickets` dedupe key becomes
     `MEMCORP-001:<scope>:<relpath>:<code>:<anchor>` — scope-stamped, path relative to the
     scope root (tighter than today's basename: same key stability under line edits, plus
     correct identity under same-basename pages in different dirs), never the line number.
   - Scope of a page resolved against the three roots from `memory_scopes.resolve_scope_dirs()`
     (the same roots `default_roots()` lints, `wikimem_syntax_lint.py:98-104`).
   - **Cross-project dedupe for USER scope:** the ticket store is per-project
     (`tickets_dir` = `<project>/.janitor/state/tickets`, `tickets.py:325-327`), and USER-scope
     pages are shared across every project on the machine — today two projects linting the same
     USER page each open a ticket. Fix: before opening a ticket for a `scope == "user"` finding,
     claim a machine-wide key under `global_state.global_state_dir()` (the daemon's singleton
     dir, `global_state.py:116`) in `memgrep-ticket-claims.json` (flock-protected
     read-modify-write, same pattern as `gs.ticket_dispatch_lock()`; claim records project +
     ts; TTL 7 days, swept each fire). LOCAL and PROJECT pages are project-relative — their
     per-project store IS the right place; no claim needed.
   - **Split tickets (B-also):** collect `atom-oversized-critical` WARN findings into a new
     catalog entry `MEMCORP-002` (`scripts/lib/issue_catalog.py`, kind `memory-corpus`, same
     HARNESS routing, severity medium, title "an atom is over 2x the size budget: {where}",
     fix names `/janitor-memory-atomize`). ONE ticket per atom (dedupe on the atom-id anchor),
     held-page exclusion applied, same USER-scope claim. Registered via `wikimem-syntax.py`'s
     `_verb_for`-style remedy naming (extend it with the new code).

Why this shape: the DETECT→SCHEDULE→EXECUTE split already exists (`ticket-dispatch.py` marker →
`[janitor-ticket]` → one agent per ticket, agent from `KIND_REGISTRY`); `memory-corpus` tickets
route to `janitor-memory-subconscious-agent` (`tickets.py:69`, HARNESS — auto-open,
auto-dispatch, no TRDD needed). A new detector would re-implement lint invocation, held-page
matching, dedupe and registration to arrive at the same cadence.

## Ticket shape (exact)

- Kind: `memory-corpus` (HARNESS). Agent: `janitor-memory-subconscious-agent`. Severity: medium.
- Title: rendered from the catalog entry with `{where}` = `<scope>:<relpath>`.
- Body fields: `**Found:** rule <code> anchor <⟦anchor-value⟧> at <path>:<line>` — page id,
  rule code, anchor; never page text, never atom/lesson content. Line number appears only in
  the human-facing `where`/`found` strings, never in the dedupe key.
- `origin`: `wikimem-syntax` (the scanner).
- REMEDY verb named in the detail (`_verb_for`): `/janitor-memory-update` generic;
  `/janitor-memory-atomize` for `atom-oversized-critical`; the janitor#138 carve-out text for
  `link-downward-cross-scope` (already implemented, keep).

## Required tests (~7)

1. **Anchor tolerated by each regex:** a finding line carrying a trailing
   `⟦anchor:atom:X⟧` is still matched by `post-edit-wikimem-lint.error_findings`,
   `_OVERSIZED_ATOM_RE`, `_ENRICH_FINDING_RE`, `_RELOCATE_LESSON_RE` (anchor AFTER the msg),
   `_RELOCATE_INERT_RE`, and parsed by `_LINE_RE` with `Finding.anchor` extracted; a line with
   an anchor between `]` and `—` is asserted NOT to match `_RELOCATE_LESSON_RE` (pins the
   placement contract).
2. **INFO never ticketed:** a findings list containing INFO lines (including `atom-oversized`
   at >1x but <2x budget) produces zero `raise_issue` calls.
3. **Held pages excluded:** findings on paths containing `agentlenspro` / `ghbook` open no
   ticket, for both MEMCORP-001 and MEMCORP-002.
4. **Dedupe on page+code+anchor:** the same (page, code, anchor) twice → one ticket,
   `seen_count == 2`; same page+code with two different anchors → two tickets; a changed line
   number with the same anchor → still one ticket.
5. **Grandfathered class produces ticket:** a fixture page missing `ocd:` lints ERROR
   `page-no-ocd` and opens a MEMCORP-001 ticket whose anchor is `field:ocd` (NOTE-2 made
   executable).
6. **Size-budget WARN → ONE split ticket:** an atom over 2x budget yields exactly one
   MEMCORP-002 ticket for that atom id; a second lint pass bumps `seen_count`, no new ticket;
   an atom between 1x and 2x yields none.
7. **USER-scope cross-project claim:** the same USER-scope finding claimed by one project is
   skipped by a second project within the TTL, and the claim is swept after expiry.

## NON-goals

- **Dispatch re-bounding.** `select_due`, `TICKETS_PER_HEARTBEAT`, `TICKETS_PER_DAY`, the flock,
  `reclaim_stale` — all verified working (`tickets.py:234-248`, `ticket-dispatch.py`); untouched.
- **Verb-close re-open mechanism** ("closed as needs-a-new-memgrep-verb re-opens when memgrep
  gains it") — post-publish refinement; existing dedupe + evidence fingerprint suffices (req 7).
- **The write gate or grandfather set** — no code added or removed from
  `write_gate_floors`/`WRITE_GATE_GRANDFATHERED_CODES`; step B only makes the grandfather set
  visible.
- **Page text in tickets** — already forbidden and unchanged.
- **Fixing findings** — the detector opens tickets; repair stays with the curator agent the
  ticket dispatches (existing separation of powers).
