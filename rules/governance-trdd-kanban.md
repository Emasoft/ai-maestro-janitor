# TRDD Kanban Governance

Applies when: working a TRDD-based kanban board, deciding whether a transition needs approval, or
reading/editing TRDD, PRRD, or spec files with `trddgrep` / `prrdgrep` / `specgrep`.

## The board is a pipeline, not a filing cabinet

The board exists to keep tasks moving, not to record that they were filed. A card that is not
moving is a defect unless it is blocked by another task, and a `blocked-by:` field must name what
blocks it — that field is a claim that must be true, not decoration: it has to name a card that is
itself still open. WIP should match capacity — roughly one card in `dev` per worker actually
working it — because a WORK column (`dev`/`testing`/`ai_review`) asserts someone is on it right
now, and an untrue column is worse than an unstarted card: it hides the stall from the only view
anyone checks.

Three obligations follow:

- **Drain by default.** Finishing a card means pulling the next one, not stopping to be asked.
  "Nobody told me to continue" is not a reason for the board to sit idle — the board itself is the
  instruction. Ask only when the choice of which card is next is genuinely unclear.
- **Blocked is the only licence to sit still**, and only when the `blocked-by:` is real.
- **WIP must match capacity.** A column claiming activity that isn't happening is a lie the board
  is telling about itself.

And the consequences worth stating, because each is a way to get this wrong anyway:

- Queueing a card into `todo` is a handoff, not a resolution — it only means something if
  something later actually pulls from `todo`.
- A card whose work is done gets closed the same session; an unclosed complete card is
  indistinguishable from an abandoned one, and it inflates the WORK columns until they mean
  nothing.
- Never mass-repair a stalled board with a script. Each card needs a per-card judgment —
  done-but-unclosed, superseded, abandoned, genuinely pending — and a scripted sweep over prose it
  can't parse destroys the audit trail it was meant to fix.
- Report the board's real state ("the pipeline isn't running"), not just the one card in front of
  you.

Does not apply to `backburner` (explicitly deferred, by design) or the terminal columns — those
are resting states. `todo` through `human_review` are not.

## Harness-scoped approval governance

Two bodies of rule — the TRDD approval-tier ladder (who must approve a TRDD before it executes,
and the `design/proposals/` → `design/tasks/` lifecycle that goes with it) and the MANAGER
exempt/non-exempt operation lists — are enacted only when this session is running inside the
ai-maestro harness. The test: the session is a registered ai-maestro agent (MANAGER, ORCHESTRATOR,
ARCHITECT, INTEGRATOR, MEMBER, CHIEF-OF-STAFF, AUTONOMOUS, MAINTAINER, or a specialist operating
under one). Outside that harness — an ordinary Claude Code session — ignore both: the session's own
Claude is the approver, the reviewer, and the mover of every kanban column, and handles the TRDD
autonomously. No second agent's sign-off is required.

Full text of both bodies, for when the harness test is true: read on demand,
`~/.claude/rules-reference/governance-trdd-kanban-full.md`.

Four things bind everywhere regardless of harness:

- USER approval before any destructive, irreversible, or outward-facing act.
- RULE 0 (CLAUDE.md) — nothing is deleted or overwritten unless git can restore it.
- Tool-only access to TRDD/PRRD/spec files (grammar below), except READING a TRDD card: once found, read the whole file.
- GOLDEN PRRD rules are USER-only — no agent, not even MANAGER, may edit, add, delete, promote, or
  demote one.

**Field decode (read-only — never write the retired form).** `approval-tier: N` is retired; decode
it, don't emit it. The live field is `min-approval-requirement:` (`none | orchestrator |
chief-of-staff | manager | user`). Legacy mapping: `0 → none`, `1 → chief-of-staff` (or
`orchestrator` when dispatch-scoped), `2 → manager`, `3 → user`. Migrate on next touch, never in a
mass rewrite — a file carries exactly one of the two fields.

**Baseline GitHub rulesets.** Applying the ratified baseline as-is is Tier-0, no approval needed.
The pair is `baseline-history-protect` and `baseline-pr-and-checks`. Two USER rulings changed
their shape and must not be reverted: `required_linear_history` is removed (nobody could satisfy
it), and the PR ruleset's `required_approving_review_count` is `0`, not `1` (GitHub forbids
self-approval, so `1` leaves every solo-owner branch unmergeable). Any deviation — a new bypass
actor, a loosened parameter, a disabled check, `evaluate`/`disabled` enforcement — needs MANAGER
approval regardless of size.

## Tool access: `trddgrep` / `prrdgrep` / `specgrep`

`trddgrep`=TRDD cards · `prrdgrep`=PRRD · `specgrep`=specs. PRRD G12.1 (GOLDEN). No `kanban`
CLI, board=`trddgrep`.

**Reading a TRDD card (USER 2026-09-23):** find it with `trddgrep`, then read the WHOLE file with
`tldr body "<file>" --from 1 --to "$(grep -ac '' "<file>")" -f text` (`grep -ac ''` counts a last line without
a final newline; `wc -l` does not; for an empty file this becomes `--to 0`, a reversed range tldr accepts but
does not document) — cmp-verified byte-identical on YAML, JSON, TypeScript, Markdown, logs, CRLF, BOM, invalid
UTF-8, empty and no-final-newline files (tldr 0.4.1). Use `trddgrep` instead only when you need a specific piece of information or a field. See `trdd-read-whole-card.md`.

**FORBIDDEN:** `cat sed awk head tail grep find less` · `Edit`/`Write` tools on any card · `Read` tool on PRRD/spec
files · `sed -i perl -pi` heredoc/redirect. Every WRITE goes through `trddgrep`/`prrdgrep`/`specgrep`.

### trddgrep — 18 verbs

| cmd | does | R/W |
|---|---|---|
| `trddgrep` | board | R |
| `next` | workable, ranked | R |
| `why <id>` | blocker chain | R |
| `unblocks <id>` | frees what | R |
| `roots` | root blockers | R |
| `show <id>` | card+STATE | R |
| `<pattern>` | search | R |
| `lint` | findings/rule | R |
| `validate` | write-gate | R |
| `fix` | repairs ALL findings on ONE target (`fix <id>` or `fix --path <file>`; `--dry-run` first); corpus-wide batch repair is `yarn trdd:fix` | W |
| `new --title T --task-type X` | mint card | W |
| `set <id> <field> <value>` | edit field | W |
| `append <id> <heading> <line>` | append | W |
| `check-box <id> <n>` | tick/untick | W |
| `move <id> <column>` | col+zone mv | W |
| `edit <id> [--at-line N] --expect X --replace Y` | guarded replace | W |
| `env` | corpus kind | R |
| `index-verify [--repair\|--all]` | integrity | R/W |

### prrdgrep / specgrep — 6 verbs, same shape

| cmd | does | R/W |
|---|---|---|
| `<tool>` | records | R |
| `show <id>` | 1 record | R |
| `<pattern>` | search | R |
| `edit <id> [--at-line N] --expect X --replace Y` | replace | W |
| `lint`/`validate` | grammar/uniq | R |
| `env` | corpus, why | R |

Both tables: no `--at-line` ⇒ own line; `--expect` guards not locates; mismatch aborts.

### Flags

| Flag | Meaning |
|---|---|
| `--design-dir <p>` | corpus root |
| `--porcelain` | TAB: trddgrep=path·id·col·zone·title; prrd/spec=path·id·line·zone |
| `--limit N` | cap rows, 0=unlimited |
| `--strict` | lint/validate: warnings fail too |
| `--min-severity warn\|error` `--rule CODE[,…]` | filter findings |
| `--column C` | board: 1 col |
| `--design-body`/`--no-design-body` | 1 half of body |
| `--no-index` | walk, skip SQLite |
| `--no-bump` | skip `updated:` bump |
| `--uncheck` | untick |
| `--approver --reason --superseded-by --clear-blocker` | move |
| `--author --assignee --column --min-approval --authority --parent --npt --eht --body` | new |
| `--expect X --replace Y [--at-line N]` | edit triple |

Exit: trddgrep `0 clean·1 findings·2 no-run`; prrd/spec `0 ok·1 no-match·2 no-run`.
STALE=retry, BLOCKED=illegal.

### Corpus / writes / exempt

cwd resolves corpus: no `--design-dir` ⇒ `<cwd>/design`. Exit 2 ONLY if none exists — if the cwd
project HAS a `design/`, the command silently targets THAT corpus. cwd selects which project you
act on. Never `cd` to retarget, pass `--design-dir`.
LOCAL `~/.claude/projects/<slug>/design` · USER `<root>`.
Unsure? `<tool> env` first.

Write gate — USER 2026-10-21: "limiting it only to ai-maestro project folder is insane"; its removal is
pending owner confirmation in the ai-maestro session. Until then, outside the ai-maestro checkout every
trddgrep write verb + `index-verify --repair`, and prrdgrep `edit`/`add`, are refused (specgrep has no gate);
`AIM_PILLAR_ALLOW_WRITE=1` lifts it. Delete this paragraph once `~/ai-maestro/lib/pillar/write-gate.ts`
no longer refuses outside the checkout (read its `WRITE_VERBS`/`writeRefusal`; never test with a live write):

`AIM_PILLAR_ALLOW_WRITE=1 trddgrep --design-dir <root> edit <id> --expect X --replace Y`

Exempt: git/wc/checksum/ls · `grep -rl` paths-only (`-rn`=read, forbidden) · PARSE/LINT-error
card `cat`-able ("not found"=wrong id, "no TRDD corpus at"=wrong `--design-dir`).

`command -v trddgrep` fails + `~/.local/bin/trddgrep` absent ⇒ INERT, ordinary tools.
More opts: `prrdgrep|specgrep|memgrep --help|-h|help`. `trddgrep`: `help` only, needs corpus
(`trddgrep --design-dir <root> help`). ai-maestro#159.
