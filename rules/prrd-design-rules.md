<!-- ai-maestro-janitor:installed-rule — installed by the ai-maestro-janitor plugin. Safe to
     delete once that plugin is gone; a rule file, never a MEMORY store. -->

> [!IMPORTANT]
> **ai-maestro-janitor rule — INERT unless the janitor is active** (`DATA` =
> `~/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/`): no `DATA` ⇒ orphan — INERT,
> and the user may delete THIS FILE only, never a memory store; `~/.claude/janitor-control/kill-switch.flag`
> (or the older `DATA/global-state/kill-switch.flag`) ⇒ deliberately stopped, INERT this
> session; else ACTIVE.

# PRRD: Project Requirements & Rules Document

> **Layering note.** This is the UNIVERSAL BASE (IND) of the PRRD
> pillar. In a standalone project the USER owns golden rules and the
> project's own Claude may revise silver rules. When the project is a
> registered ai-maestro agent workdir, the server-installed overlay
> `aimaestro-prrd-governance.md` EXPANDS this base with the per-title
> authority matrix, `$AID_AUTH` enforcement, and COS-routed proposal
> queues — it never restates this base.

**Rule:** a project has at most ONE authoritative rules document — the **PRRD** — at
`<project-root>/design/requirements/PRRD.md` (`prrdgrep init` creates it when missing),
git-tracked, never gitignored. Every agent that authors a TRDD, writes code, produces an
artifact, or proposes a design decision in that project MUST read the PRRD (if any) first and
adhere to it. The PRRD is the project's constitution; it overrides any general convention an
agent would otherwise apply. When a PRRD exists, there is no substitute for it.

> **FULL REFERENCE (read on demand — do NOT paste it here):**
> `~/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/rules-reference/prrd-design-rules-full.md`
> It holds the file anatomy, the proposal-queue schema, the `get-prrd.py` /
> `prrd-edit.py` / `findprrd.py` command surfaces, the mirror (§0) discipline, the
> bootstrap + migration procedures, the grep cheat-sheet, and the anti-patterns.
> Everything below is normative on its own.

## No PRRD.md, or no design folder at all

Run `prrdgrep init --scope project` (or `--scope local` / `--scope user`) if `prrdgrep help`
lists it: it creates that scope's design folders and an empty PRRD.md. If not, say so once and
proceed — per USER directive 2026-11-03, an exception to "file the missing verb and stop". No
PRRD, or an empty one, means no project rules: proceed unconstrained, never waiting for the
USER's requirements.
Golden rules come later, only from the USER (`prrdgrep add golden "<text>" --user`); silver
from the project's own Claude outside the harness (`prrdgrep add silver "<text>"`), the MANAGER
inside it.

## The two tiers

- **🥇 GOLDEN — set by the USER, immutable to everyone else.** Not even the MANAGER may
  edit, add, delete, promote, or demote a golden rule. An agent that thinks one is wrong
  files a **proposal** and waits for the user.
- **🥈 SILVER — MANAGER-mutable (no harness: the project's own Claude).** It may
  add/revise/delete/promote silver rules without user approval. In the harness every other
  agent proposes; team-internal agents route it via their CHIEF-OF-STAFF.

Both live as one flat bullet list per section in `PRRD.md`. No sub-sections, nested headings,
or tables of rules.

## Rule identity — `<letter><number>.<version>`

```
- **G7.4** — <rule text, one rule per bullet>
- **S64.134** — <rule text>
```

| Piece | Meaning | Mutable? |
|---|---|---|
| **letter** `G`/`S` | current authority — golden or silver | YES — flips on promote/demote |
| **number** | globally unique id, **never reused** (even after deletion) | NO |
| **version** | edit counter, bumped on every text change | forward only |

**Numbers are unique across BOTH tiers** — `G7` and `S7` cannot coexist. Promote/demote
flips ONLY the letter; the number and version are unchanged (`S70.3` → `G70.3`). Editing
the text bumps only the version (`S70.3` → `S70.4`).

**This is the load-bearing invariant:** a citation by number always points at the same rule
regardless of the letter in front of it. Tools MUST accept the number alone and ignore any
G/S the caller supplied — the letter is for human readers, the number is for machines.

## Citation grammar

`PRRD G64.134` — space mandatory (for grep), letter written for the
human reader, version pinned. `PRRD G64` (no version) means "whatever rule 64 says now" —
a floating claim. Use the pinned form for a claim about the rule as it exists today.

## Authority

| Actor | GOLDEN | SILVER |
|---|---|---|
| **USER** | edit/add/delete/promote/demote | yes |
| **MANAGER** | **NO** — may only forward the user's intent | add/revise/delete without user approval |
| other agents, in the harness | no | no — **propose** |
| own Claude, no harness | no | add/revise/delete |

`prrd-edit.py` enforces this: a non-MANAGER silver edit is refused (`403 — propose via
COS`); a MANAGER golden edit is refused (`403 — golden rules are user-only`). Outside the
harness the project's own Claude edits silver rules without `--user`; golden rules always need
the USER (`--user`).

## Cross-reference with TRDDs

Every TRDD constrained by PRRD rules MUST cite them:
- **frontmatter** — `relevant-rules: [3, 27, 64.134]` (bare numbers; pinned versions ok),
- **body** — inline as `PRRD G64.134`.

A TRDD with no `relevant-rules:` claims to be unconstrained by any project rule. That is
possible but uncommon — verify it is genuine (with no PRRD, `[]` needs no check).

## Recommended baseline golden rule G1.1 — GitHub authorship self-identification

Every AI Maestro project's PRRD SHOULD carry this as its first golden rule: every agent
that writes to GitHub MUST begin the body with a one-line self-identification of which
agent/role/plugin authored it (all agents share one human-owner GitHub identity), and the
line carries NO `@` — a pasted template with a bare handle PAGES a real account. GOLDEN
because it is an anti-impersonation convention the MANAGER must not weaken. Recommended
line text + the janitor#198 incident: the FULL REFERENCE above.

## Does NOT apply to

Plugin-level conventions (they live in the plugin's own docs), the general-purpose rules in
`~/.claude/rules/`, one-off decisions captured in a TRDD
(they constrain only that TRDD's scope), or security frameworks the project merely consumes
(reference them **inside** a PRRD rule; don't paste the framework in).
