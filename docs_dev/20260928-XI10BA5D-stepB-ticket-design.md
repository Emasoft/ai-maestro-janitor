# TRDD-XI10BA5D Step B — the ticket consumer (design only)

Date: 2026-09-28. Design document; no repo code changed. The Rust side
(`scripts/memgrep/src/*`) is owned by another session's lean-worker and is
untouched by this design — only the shape of one appended output field is
specified here, and the card already measured (commit-recorded, B line of the
implementation plan) that all three lint-output regexes tolerate trailing
fields.

Consumers measured in this design (all under
`~/Code/AI-MAESTRO-JANITOR/ai-maestro-janitor/scripts/`):

| What | Where |
|---|---|
| Lint stdout format `SEV path:line [code] — msg` | `memgrep/src/memory.rs::cmd_lint_cli` (line ~5654) |
| The three lint-output regexes (the "measured" claim) | `wikimem_syntax_lint.py:46` (`_LINE_RE`), `lib/memory_content_precheck.py:170` (`_OVERSIZED_ATOM_RE`), `lib/memory_content_precheck.py:1377` (`_ENRICH_FINDING_RE`) |
| Existing ticket queue (dedupe, statuses, dispatch) | `lib/tickets.py` |
| Ticket scheduler (emits bare `[janitor-ticket]`) | `detectors/ticket-dispatch.py` |
| Issue catalog (`MEMCORP-001` → `memory-corpus` HARNESS kind) | `lib/issue_catalog.py:238` |
| Existing partial ticket filer (the thing step B generalizes) | `detectors/wikimem-syntax.py::_file_tickets` |
| Held-page markers (`agentlenspro`, `ghbook`) | `detectors/wikimem-syntax.py:192` (`_HELD_PAGE_MARKERS`) |
| Dispatch bound `min(per_fire, budget_left, per_fire - inflight)` | `lib/tickets.py:243` (`select_due`) |

---

## 1. The anchor field appended to lint output lines

### Current line (unchanged, WM-LINT-06)

```
SEVERITY path:line [code] — message
```

### New line — one trailing field, TAB-separated

```
SEVERITY path:line [code] — message\tanchor:<value>
```

- Exactly one space-free token, preceded by a **TAB** (not a space). Rationale:
  every existing parser regex ends with `(?P<msg>.*)$` or `(?P<msg>…)$` — a
  TAB-terminated field lands inside `msg` for old parsers (they keep parsing;
  the anchor text just rides the message tail) and is trivially split off by
  new ones (`line.split("\t")`). A space-separated token would also work for
  the regexes but is easier to confuse with the prose; the TAB makes the
  boundary unambiguous for `awk`-style consumers too.
- The field is `anchor:<value>` with `value` matching `^[A-Za-z0-9._@/-]+$` —
  no spaces, no brackets (a bracket inside a finding line is how consumers
  find the `[code]`; the anchor must never create a second bracket group).
- Empty anchor: the field is **omitted entirely** rather than printed as
  `anchor:` — old and new parsers both see a line identical to today's.

### Anchor values per finding level — never a line number

| Finding level | anchor value | Examples |
|---|---|---|
| **Page-level** (frontmatter / section checks: `page-no-ocd`, `page-no-lmd`, `page-no-description`, `page-no-notes-section`, `page-description-*`, `page-unclosed-fence`, `control-byte-in-page`, `publish-globally-*`, `superseded-atom-no-delimiter-heading`) | the frontmatter field name or section heading the finding is about | `anchor:ocd` · `anchor:lmd` · `anchor:description` · `anchor:notes-section` · `anchor:fence` · `anchor:publish-globally` |
| **Atom-level** (`atom-*`: `atom-no-keywords`, `atom-keywords-too-few`, `atom-keywords-duplicated`, `atom-oversized`, `atom-bad-bracket`, `atom-unclosed-props`, `atom-dropped-props`, `atom-unquoted-desc`, `atom-no-ocd`, `atom-no-lmd`, `atom-bad-ocd`, `atom-bad-lmd`, `atom-after-footer`, `atom-dup-id`) | the atom id **with** its leading `^` | `anchor:^MEMGREP-INDEX-HEALTH` |
| **Lesson-level** (`lesson-*`, `footnote-dangling-ref`) | the lesson's **stable `id:` prop when present, else the `[^label]` footnote label** with leading `@` | `anchor:@ATOM-9X2K4QT1` · `anchor:@1` |
| **Cross-page** (`atom-dup-id`, `link-one-sided`, `link-downward-cross-scope`) | same rule as the level that owns the finding (atom id / link source) | `anchor:^MY-ATOM` |

Design decisions embedded in that table:

- **Line number is never the anchor.** This is the card's recorded rule
  ("dedupe key = page + rule code + stable anchor; never a line number") and
  the reason `detectors/wikimem-syntax.py::_file_tickets` already dedupes on
  `code + basename` alone. The anchor refines that: today's key cannot
  distinguish two defects of the SAME code on the SAME page (two thin atoms);
  with the anchor it can, without becoming line-sensitive.
- **Atom ids carry `^`**, matching how the corpus itself addresses atoms
  (`recall <id>`'s marker grammar). The `^` never collides with the anchor
  charset regex above (add `^` to it: `^[A-Za-z0-9._@/^/-]+$`).
- **Lesson anchors prefer the stable `id:` prop** (the card: the `[^N]` label
  renumbers; the card's dedupe section says "stable anchor … lesson id").
  Lessons without `id:` fall back to the label — imperfect (renumbers), but
  the finding that reports the missing id (`lesson-no-id`) anchors on exactly
  that label, so the "add an id" fix ticket survives renumbering only until
  the fix lands; after it lands the next lint re-files nothing (the defect is
  gone).
- **Re-mint rule** (card §"Dedupe key refinements"): when a split or
  whole-page replace re-mints atom ids, the ticket whose anchor no longer
  appears in lint output simply stops being refreshed; its close/re-open
  behavior is defined in §3, not in Rust.

### What Rust prints vs what Python parses

Rust appends the field at the single print site (`cmd_lint_cli`'s `println!`)
— one line changed, exactly the "trailing anchor field" of the card's B line.
Python's `parse_findings` (`wikimem_syntax_lint.py`) grows one pre-step:
strip and capture a trailing `\tanchor:…` before regex matching. `Finding`
grows `anchor: str = ""` (default empty — an old binary degrades to
anchor-less findings, which dedupe like today's behavior, never worse).

---

## 2. The Python consumer

### 2a. Where it parses lint output

**Reuse `wikimem_syntax_lint.parse_findings`, do not write a second parser.**
The one-parser law is already paid for in this repo twice (the Python port of
the lint rules was deleted in favor of shelling out; `memory_content_precheck`
asks lint rather than re-deriving). The consumer:

1. calls `wikimem_syntax_lint.run_lint()` (the fixing variant — the heartbeat
   cadence, per the 2026-08-29 owner ruling, is a data-integrity precondition,
   not a write);
2. filters `f.sev != "INFO"` — **the INFO-tier skip**. INFO is the
   non-defect tier by construction (`lesson-uncited` is the blessed page-level
   lesson shape, 57% of one measured corpus); the card says "INFO never
   ticketed" and the severity model's own docstring supplies the reason. WARN
   and ERROR both ticket.
3. filters `_held(f.path)` — see 2d;
4. opens one ticket per deduped finding — see 2b.

The consumer is a **detector** (`detectors/wikimem-ticket-consumer.py` or
folded into the existing `wikimem-syntax.py` — recommendation below), not a
standalone CLI, because the ticket system's entry points are detectors and the
heartbeat cadence is what bounds re-filing.

**Fold into `wikimem-syntax.py` rather than a new detector.** That detector
already: runs the exact lint pass, carries `_HELD_PAGE_MARKERS` + `_held()`,
carries `_verb_for(code)` (the remediation map step B needs), and already
files `MEMCORP-001` tickets (`_file_tickets`). Step B is this file's
`_file_tickets` upgraded from ERROR-only/anchor-less to
WARN+ERROR/anchored, plus the needs-verb state. One producer of wikimem
tickets, one dedupe surface, no second cron entry to reason about.

### 2b. Dedupe key construction

Card rule: `dedupe key = page + rule code + stable anchor`. Concretely:

```
dedupe_key = f"MEMCORP-001:{Path(f.path).name}:{f.code}:{f.anchor}"
```

- Page basename, not full path — matches the existing
  `wikimem-syntax.py::_file_tickets` decision (adversarial review 2026-09-25):
  the LOCAL/PROJECT/USER roots are absolute and machine-shaped; the basename
  is stable across clones and safe to show.
- `f.anchor` is the new trailing field; when the installed binary predates it,
  `anchor` is `""` and the key collapses to today's
  `MEMCORP-001:{base}:{code}` — old-binary behavior is preserved bit-for-bit.
- `tickets.open_ticket` already bumps `seen_count` on an open same-key ticket
  (`lib/tickets.py:484-489`) — the "50 findings of the same defect are ONE
  ticket" behavior. No per-call cap is added: the card records the owner's
  "no per-call cap" ruling, and `open_ticket`'s dedupe is the flood guard.
- The USER-scope page linted from two projects problem (card §"Ticket
  plumbing"): tickets are stored under `state.state_dir()/tickets/`, which
  resolves to the janitor's **user-level** state dir — one machine-wide
  ticket store, so the second project's raise finds the open ticket and bumps
  `seen_count` instead of opening a second. Nothing new to build; it falls out
  of the store's location. (Verified: `tickets_dir()` →
  `state.state_dir()/tickets`; `state_dir()` → `janitor_root()/state`, the
  global plugin data dir, not the project's `.janitor/state`.)

### 2c. Ticket body template

Through `issue_catalog.raise_issue("MEMCORP-001", …)` — the existing HARNESS
path (`kind="memory-corpus"` → agent `janitor-memory-subconscious-agent`,
severity `medium`, auto-open, auto-dispatch). The body carries **ids only**:

```
**MEMCORP-001** (memory-librarian, severity `medium`)

**What:** <catalog what text — unchanged>

**Why it matters:** <catalog why text — unchanged>

**Fix to attempt:** <catalog fix text — unchanged>

**Found:** rule <code> at <path>:<line>; anchor <anchor>; remedy: <_verb_for(code)>
```

- `path:line` in **Found** is the display locator (a human wants to jump
  there); the dedupe key and the agent's matching logic use the anchor. This
  split is the same one `_file_tickets` already makes ("The ledger still shows
  the newest line via `where`").
- `found` is passed through `raise_issue`'s data channel, which sanitizes
  (`_clean` → `state.sanitize_for_drift_line`): page text can never ride in —
  and the template never asks for it. Card rule "ticket bodies carry page id,
  rule code and anchor, never page text (LOCAL pages hold private paths)".
- `_verb_for(code)` names the memgrep verb / chore that would fix the finding
  (`/janitor-memory-atomize` for `atom-oversized`, `/janitor-memory-update`
  generic, "the agent's own scope decision" for `link-downward-cross-scope`).
  Step B extends the map per code; unknown codes keep the generic remedy —
  never a guess.

### 2d. The held-pages exclusion list

**Where the hold lives today:** `detectors/wikimem-syntax.py:192` —
`_HELD_PAGE_MARKERS = ("agentlenspro", "ghbook")`, matched lowercased
substring on the finding path (`_held()`). It is a hardcoded tuple in the
detector, recorded by TRDD-FVYV6RSG ("pages under another project's corpus
are NOT the janitor's to repair").

**How step B reads it:** unchanged, same file (step B lives there per 2a).
Two upgrades only:

1. **Apply the hold to the whole ticket path, not just the ERROR tier.**
   Today `_file_tickets` skips held pages for ERROR findings; with WARN now
   ticketing, the hold runs before every `raise_issue` call, which is where
   it already sits — one loop, hold first. The card's release condition
   ("the ticket path respects the owner hold … or the owner is told") is then
   satisfied structurally: no code path that opens a wikimem ticket can
   bypass `_held()`, because there is exactly one.
2. **Count, then surface the exclusion.** A held finding silently dropped is
   invisible the way janitor#191 (the silent-clean lint) was invisible. The
   detector logs held-skip counts via `state.log_line` (findings ledger, not
   heartbeat stdout — the quiet contract) and includes them in the
   `wikimem-syntax` summary line's parenthetical only when the count changes.
   No new state file.

**Why markers, not a list file:** two pages, owner-decided, stable across
machines; a config file adds a second place to hold the same decision with no
second decision to make. If the list grows past a handful, promote it to a
state-dir file then — one line, not a mechanism, now.

---

## 3. Dispatch-bound integration

### 3a. Flow into the existing `[janitor-ticket]` path — zero new machinery

The consumer never dispatches; nothing in this design touches dispatch. Flow:

1. Consumer (heartbeat fire) → `raise_issue` → `tickets.open_ticket` →
   ticket JSON under `<janitor_root>/state/tickets/T-*.json`, status `open`.
2. `detectors/ticket-dispatch.py` (already on the roster, 300s cadence,
   dispatch.py:379) picks it up on its next fire:
   `select_due` applies `slots = min(per_fire, budget_left, max(0, per_fire -
   inflight))` (`lib/tickets.py:243`) — the measured bound the card cites.
   `TICKETS_PER_HEARTBEAT=2`, `TICKETS_PER_DAY=20` defaults bound the flood
   the "no per-call cap" ruling could otherwise produce.
3. Marker `[janitor-ticket]` + `T-<id> · janitor-memory-subconscious-agent`
   lines → the heartbeat protocol spawns one agent per ticket.
4. Agent starts via `ticket_cli start` (refuses non-in-flight — the
   forge-proof property, `ticket-dispatch.py` docstring), fixes the page with
   a memgrep verb, closes via `ticket_cli close --status resolved`.

A batch of 50 new findings therefore opens 50 tickets (the owner's explicit
ruling) but **dispatches 2 per heartbeat, 20 per day**, oldest-first,
severity-ordered. The queue is the shock absorber; that is what it is for.

### 3b. The needs-verb state

Card: "A ticket closed as 'needs a new memgrep verb' records that verb's name
and re-opens when memgrep gains it. The findings ledger quiet-filters, so
these suppressed issues need their own listing to stay visible."

**State: reuse `needs_human`, don't add a status.** The resolution string is
machine-checkable and the verb name is data:

```
ticket_cli close T-<id> --status needs_human \
    --resolution "needs-verb: memgrep <verb-name>"
```

Why this and not a new `NEEDS_VERB` status:
- `needs_human` is already terminal and non-retrying (no re-dispatch loop —
  the exact property the card asks for), already surfaced on every fire by
  `ticket-dispatch.py`'s stuck-loop (so a needs-verb ticket is *visible* by
  existing machinery, not silent), and already has a `retry` escape hatch.
- A new status would touch `TERMINAL`, `DISPATCHABLE`, `select_due`, the CLI,
  the docs — five places — for a state one resolution-string already
  distinguishes.
- The agent-side contract: a curator agent that reaches for a verb that does
  not exist closes with `needs-verb:` instead of retrying into `FAILED` (no
  attempt-burning, no loop) — the same rationale as issue #213's
  `mark_needs_human`.

**Suppression from re-filing:** `open_ticket`'s dedupe loop skips terminal
statuses when looking for open tickets… which means a closed needs-verb
ticket would normally be re-opened as a NEW ticket next lint. The consumer
therefore checks the terminal archive before raising:

```python
# in _file_tickets, before raise_issue:
prior = tickets.load(...)  # not knowable by id — instead scan closed dir:
```

Concretely: the consumer loads
`(tickets_dir / "closed")/*.json` once per fire (bounded, same cost class as
`load_all`), builds
`suppressed = {t.dedupe_key for t in closed if t.status == NEEDS_HUMAN and
t.resolution.startswith("needs-verb:")}`, and skips raising any finding whose
computed dedupe key is in `suppressed`. When the verb lands (memgrep gains
it), the fix is one `ticket_cli retry T-<id>` — `retry` un-archives, the
next lint's finding then bumps the live ticket instead of being suppressed,
and the suppress set naturally drains as tickets get worked. No new state
file, no cron, no watcher.

**The listing** (card: "stays visible in a listing"): extend
`ticket_cli list --all` with no new subcommand — needs-verb tickets are
already in the archive and `list --all` already prints it; the only change is
the `_fmt` row marking. Cheaper and sufficient: the stuck-loop already prints
every `needs_human` ticket on every fire, so visibility exists today;
`/janitor-support-tickets list --all` is the human surface. Record the
verb-name listing as part of the stuck-line text (it already prints
`t.title[:80]`; the resolution is one `show` away). **Nothing new to build
for visibility** — the card's requirement is already satisfied by
`needs_human`'s existing surfacing; note this in the implementation, don't
add code.

---

## 4. Open questions (owner / step-3 dependencies)

1. **Dedupe keep-or-drop is still pending the owner** (asked 2026-09-23,
   card §"Owner questions"). This design KEEPS it (`open_ticket` native) and
   adds the anchor to the key. If the owner drops the dedupe, delete the
   anchor from the key and accept one-ticket-per-finding; the anchor field
   stays useful for the body and the matching logic regardless.
2. **Strict-vs-introduce-only is decided by inertia** (NOTE-B,
   122a5a00): the strict table is the recorded default. Step B is unaffected
   either way — tickets fire on findings ON DISK under both readings; only
   the gate cares. No dependency, recorded so nobody adds one.
3. **`ticket_cli close --status needs_human --resolution "needs-verb:…"`**
   is the proposed close form for a curator agent to emit. Owner should
   confirm the exact prefix (`needs-verb:`) since the suppression scan parses
   it — or confirm a dedicated `mark_needs_verb()` helper in `tickets.py`
   instead (one pure function + one CLI flag; still no new status).
4. **Anchor regex charset** — `^`, `/`, `@`, `.` included above. If Rust
   emits anything else (e.g. an anchor containing a TAB is impossible by
   construction, but a future anchor with a space would split the field),
   the completeness test Rust's step adds must pin the charset; Python
   tolerates by ignoring malformed anchors (dedupe falls back to
   anchor-less = today's key).
5. **Fold vs. new detector** — this design folds step B into
   `wikimem-syntax.py`. If the owner prefers a separate
   `wikimem-ticket-consumer.py`, the design is unchanged; only the file
   boundary moves, and `_HELD_PAGE_MARKERS`/`_verb_for` move with it (they
   must not be duplicated).
6. **Severity mapping for WARN tickets** — `MEMCORP-001` is `medium` by
   catalog default; ERROR findings currently inherit that. If the owner wants
   ERROR→`high`, it is one `severity=` argument at the `raise_issue` call
   site (already accepted by the API); the design leaves both tiers `medium`
   until asked.
