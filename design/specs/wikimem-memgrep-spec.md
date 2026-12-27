---
spec: wikimem-memgrep
spec-version: 4.1.0
status: normative
created: 2026-07-23T15:03:35+0200
updated: 2026-12-27T13:58:04+0100
maintainer: ai-maestro-janitor
project-id: ai-maestro-janitor
requested-by: Emasoft (owner request, 2026-07-23)
implementations:
  - "the recall + authoring RULE — ~/.claude/rules/markdown-memory-recall.md (teaching prose) + rules/references/markdown-memory-recall-full.md (on-demand detail) — canonical repo Emasoft/ai-maestro-janitor"
  - "memgrep — the Rust CLI + SQLite sidecar index — scripts/memgrep/src/{main.rs,memory.rs,index.rs} (this repo)"
  - "the editorial + safety layer — scripts/lib/{memory_txn,memory_edit_verify,memory_scopes,memory_settings}.py, scripts/memory_txn_cli.py, scripts/wikimem_syntax_lint.py, scripts/detectors/{wikimem-syntax,memory-maintenance,memory-librarian,memory-scope-leak}.py (this repo)"
  - "the single curator agent + per-chore skills — agents/janitor-memory-subconscious-agent, skills/janitor-memory-{recall,write,update,bootstrap,record-recent,atomize,repair,split,merge,consolidate,conflict,harvest,frequency} (this repo)"
  - "the PRIVATE user-memory subsystem — scripts/lib/user_mem_lib.py, scripts/hooks/on-prompt-submit-user-mem.py, commands/janitor-memory-user-{add,search,share}.md (this repo)"
  - "the proactive surfaces + scheduler — scripts/hooks/{on-prompt-submit-autorecall,post-edit-memory-correction}.py, scripts/lib/{memory_breadcrumb,memory_settings,memory_content_precheck,memory_migrate}.py, scripts/{memory_settings_cli,migrate_memory_scope}.py, scripts/detectors/{memorize-nudge,memgrep-index-health}.py (this repo)"
---

# The wikimem + memgrep conformance SPEC

**This file is the SPEC, not a rule.** It is the single, versioned, normative source the
wikimem memory system and its `memgrep` engine conform to. The implementations carry the
teaching prose (the recall rule) and the executable logic (the Rust CLI, the Python editorial
layer); this carries the testable contract. On any disagreement, the spec is the arbiter.

The system it specifies: a markdown **memory corpus** that is a navigable **wiki** of
knowledge ATOMS, indexed **by the question a future session will ask** (the symptom), recalled
and mutated through the `memgrep` CLI, corrected by **supersession never deletion**, and
maintained under a **separation of powers** — an agent authors and corrects content; the
janitor reorganises structure and surfaces contradictions but never edits a fact.

## WM-GREP — how to grep this spec

This is a REFERENCE doc: every normative clause starts with a stable `` `WM-<FAMILY>-NN` ``
anchor and a bold key-phrase, so you grep to the clause instead of reading through.

```text
WM-GREP  all clauses of a family:   grep 'WM-ATOM'   (SCOPE WIKI NOTE ATOM LES RCL SCORE IDX BENCH AUTH CLI BASE FACT LINT MIG TXN SEP UMEM SURF SCHED HARV BOOT)
WM-GREP  one clause by id:          grep 'WM-ATOM-03'
WM-GREP  the authoritative verbs:   grep -A20 '@spec:memgrep-verbs'
WM-GREP  the atom / lesson grammar: grep -A6  '@spec:atom-grammar'   /  '@spec:lesson-grammar'
WM-GREP  the version stamp:         grep '^spec-version:'
WM-GREP  families: META=arbiter VER=versioning SCOPE=3-scope-model WIKI=wiki-layer
WM-GREP            NOTE=page-format ATOM=atom-model LES=lesson+supersession RCL=recall
WM-GREP            SCORE=ranking IDX=index+freshness BENCH=retrieval-benchmark
WM-GREP            AUTH=authoring-contract CLI=memgrep-verbs BASE=base-grep-mode FACT=fact-lines
WM-GREP            LINT=lint-contract MIG=migrate
WM-GREP            TXN=editor-safety SEP=separation-of-powers UMEM=private-user-memory
WM-GREP            SURF=proactive-surfaces SCHED=maintenance-scheduler HARV=harvest/raw-buffer
WM-GREP            BOOT=bootstrap+simple-skills CHK=conformance MNT=maintenance
```

## WM-META — the arbiter, and the anti-drift discipline

`WM-META-01` **arbiter** — this file is the single versioned normative source; where an
implementation and this spec disagree, THE SPEC WINS. Implementations cite it and conform.

`WM-META-02` **not-a-mirror** — the spec MUST NOT re-narrate the recall rule's teaching prose.
It states VALUES + `MUST`-assertions + the grammars + the boundary tests; the teaching prose
stays in `markdown-memory-recall.md`, the on-demand detail in its reference doc, the executable
logic in `memgrep` and the Python layer. A prose copy is a third disagreeing source waiting to
drift.

`WM-META-03` **why-it-exists** — the corpus's core invariants (the atom grammar, the lesson
form, the recall-by-symptom law, never-delete) live duplicated across the rule, the reference,
the Rust write verbs, the Python verifiers, and ten skills, with no arbiter. Two
independently-authored halves with no shared source is how a memory system silently rots: a
verb emits one shape while a skill hand-writes another, and recall quietly stops finding notes.

`WM-META-04` **the one law above all** — a memory is worthless if it cannot be FOUND from the
symptom. Every other clause serves WM-RCL-01. When two clauses appear to conflict, the reading
that preserves symptom-recall wins.

`WM-META-05` **absence-is-a-gap-NOT-a-delete-license** — `MUST` (the safety invariant): a
behavior, file, store, verb, flag, detector, hook, or clause that is PRESENT in the
implementation but ABSENT from this spec is a spec GAP to be FILED (and the spec MINOR-bumped
to cover it), NEVER a non-conformance to be removed. An agent `MUST NOT` delete, disable, or
"clean up" any implemented behavior on the grounds that the spec does not mention it. The spec
is authoritative for what the artefacts MUST do, not exhaustive for everything they MAY do; the
implementation is the ground truth for what EXISTS. Conformance means the implementation
satisfies every `MUST` here — not that it does ONLY what is written here.

`WM-META-06` **deletion-needs-provenance-not-silence** — `MUST`: the only sanctioned removals
are those WM-LES-06 already names (a page memgrep cannot PARSE → repair; a page whose atoms all
migrated away → structural removal), and each is proven safe by the WM-TXN verify oracle. Any
other removal of memory content or memory machinery requires an explicit human decision recorded
in a TRDD — never an inference from this spec's silence. When in doubt, PRESERVE and file a gap
(WM-META-05).

## WM-VER — versioning & conformance

`WM-VER-01` **semver-bump** — `spec-version` is semver. MAJOR = a `MUST` changes (a grammar
field renamed/removed, a scope root moved, a verb's contract changed, a lint check's verdict
inverted). MINOR = an optional field, a new verb, a new lint check, or a non-breaking
clarification (incl. adding a clause). PATCH = wording only.

`WM-VER-02` **conforms-to** — an implementation MAY declare `conforms-to-spec:
wikimem-memgrep@<version>`. A declared version ≠ this file's `spec-version` is a DETECTABLE
conformance failure — the whole point of the stamp.

`WM-VER-03` **clause-ids-stable** — every `WM-<FAMILY>-NN` id is STABLE, never reused, and
append-only. A conformance check may cite a clause by id; deleting a clause tombstones its id
(never re-assign it).

`WM-VER-04` **grammar-blocks-are-extracted** — the `@spec:`-marked verbatim blocks (verbs,
atom grammar, lesson grammar, scope table) are the machine-authoritative contract; a
conformance test extracts them verbatim and asserts the implementation matches. Prose around a
block never overrides the block.

## WM-SCOPE — the three-scope model + the write gate

`WM-SCOPE-01` **three-roots** — `MUST`: every note lives under exactly one of three roots, and
the ROOT decides its git fate:

<!-- @spec:scope-roots v1 — authoritative; the conformance test extracts the block below verbatim -->
```text
LOCAL    ~/.claude/projects/<slug>/memory/            outside any repo, never pushed        machine-private
PROJECT  <git-root>/.claude/project/memory/           git-tracked AND pushed to every clone  machine-agnostic
USER     <janitor-plugin-DATA>/memory/                never in a repo                        true across all projects
```

`WM-SCOPE-02` **slug** — `<slug>` is the project's absolute path with every non-alphanumeric
character replaced by `-`; LOCAL memory and LOCAL-scope TRDDs share the SAME slug root.

`WM-SCOPE-03` **the-write-gate** — before writing to PROJECT scope, `MUST` answer: *"would this
fact be TRUE and USEFUL for a stranger who clones this repo on a DIFFERENT machine?"* No →
LOCAL (or USER). PROJECT memory is PUSHED, so a machine-private fact written there leaks to
every future cloner.

`WM-SCOPE-04` **local-forcing-signals** — any of these forces LOCAL: an absolute `$HOME` path,
a username / hostname / email / secret, a private project name, the phrasing "on THIS machine"
/ "the owner decided", or one box's install state. A note MAY split: machine-agnostic fact →
PROJECT, per-machine state → LOCAL, cross-linked.

`WM-SCOPE-05` **unsure-is-local** — `MUST`: when scope is uncertain, choose LOCAL. Promoting
LOCAL→PROJECT later is deliberate; a leaked machine-private note is already pushed.

`WM-SCOPE-06` **precedence** — on a fact conflict across scopes, the MORE SPECIFIC scope wins:
**LOCAL > PROJECT > USER**.

`WM-SCOPE-07` **user-root-is-fixed** — the USER root is the janitor plugin's DATA memory dir, a
HARD-CODED path — never `${CLAUDE_PLUGIN_DATA}` of the *running* plugin, which is a different
plugin's dir.

`WM-SCOPE-08` **user-mirror** — `MUST`: the USER corpus has a backup MIRROR OUTSIDE the plugin
DATA dir (`~/.claude/ai-maestro-janitor-memory/`) so it survives a plain plugin uninstall (the
DATA dir is deleted on uninstall). SessionStart syncs primary→mirror and restores mirror→primary
after a data-dir loss (`memory_scopes.{resolve_user_mirror_dir,sync_user_memory_mirror}`). The
mirror is a memory STORE — never deleted as "junk".

`WM-SCOPE-09` **project-memory-is-git-tracked** — `MUST`: `<repo>/.claude/project/memory/` is
git-TRACKED and MUST NOT be gitignored (a gitignore-exception is enforced so PROJECT memory is
pushed and shared); the `project-memory-tracked` detector polices this.

`WM-SCOPE-10` **scope-migration-is-guarded** — re-scoping a LOCAL corpus to PROJECT
(`migrate_memory_scope` / `memory_migrate`) is a two-phase, human-reviewed operation: a
read-only privacy-scan classifier (`privacy_scan`/`classify_text`) proposes which notes are
PROJECT-safe, and the apply is gated by an ownership guard (`check_ownership` — refuses unless
running inside the repo it writes to) + a re-classify-now proof that the reviewed plan still
matches reality. A privacy-flagged note is NEVER auto-promoted.

`WM-SCOPE-11` **wiki-subnamespace-vs-raw-buffer** — each scope root has a CURATED
`wiki/` sub-namespace (`resolve_wiki_dir`) distinct from RAW harness buffer notes at the root;
`is_curated_wiki_page` is the discriminator that decides which editorial passes and which lint
apply. Both are memory — neither is scratch to be cleared (see WM-HARV).

## WM-WIKI — the wiki layer

`WM-WIKI-01` **navigable-not-a-pile** — the corpus is a WIKI, not a flat bag of notes. Every
page is one of three tiers.

`WM-WIKI-02` **tiers** — a **hub** is one functionality's overview (carries `globs:` — the
files it owns); an **aspect** is a general rule shared by many elements (it RADIATES an
`## Applies to` list down); a **component** is ONE element's page (it RECEIVES, carrying
`## Governed by` up-links, and never re-copies a governing rule).

`WM-WIKI-03` **one-element-one-page** — `MUST`: one element = one page. A page that has grown
to cover two subjects is a WM-MIG / split candidate.

`WM-WIKI-04` **the-link-law** — `MUST`: every link is bidirectional. If A links to B, B links
to A — `Applies to` ↔ `Governed by` across tiers, `See also` ↔ `See also` laterally. Both ends
are wired in the SAME edit. A one-sided link is a WM-LINT defect.

`WM-WIKI-04a` **the-link-law-is-a-WITHIN-LAYER-law** — `MUST`: the reciprocity requirement
applies ONLY between pages in the SAME scope. A cross-scope edge is legal in one direction only
(WM-SCOPE), so it can NEVER be reciprocated — the reply would itself be a forbidden downward
link. Applying the LINK LAW across layers therefore reports every LEGAL upward link as a
violation, which is the lint punishing exactly the behaviour the model requires. Measured on the
live corpus when the scoping was added: one-sided-link reports fell **76 → 58**, i.e. 18 were
pure false positives.

**Generalisable:** when two rules constrain the same edge set, check that they cannot contradict
each other on any edge. Here "links are symmetric" and "cross-layer links are one-way" are
individually correct and jointly unsatisfiable for a cross-layer edge — so one must be scoped.
A lint that fires on correct behaviour trains people to ignore the lint.

`WM-WIKI-05` **relocate-never-delete-a-link** — when a lesson or fact MOVES to its rightful
owner page, the source keeps a `[[link]]`, never a hole; no knowledge is deleted, only
relocated (this is WM-LES-06 applied to structure).

`WM-WIKI-06` **entry-point** — each scope root has ONE overview/entry page (`memgrep overview
<root>`) that links out to the deeper pages; a fresh session navigates from it.

`WM-WIKI-07` **typed-reciprocity** — `MUST` (TRDD-F8EIVTSG D4): the link law (WM-WIKI-04) is checked
TYPED and within one scope (WM-WIKI-04a). An `## Applies to` edge from A to B needs a
`## Governed by` edge from B to A, and the converse; a `## See also` edge needs a `## See also`
edge back. A reciprocal edge of the WRONG type does not satisfy the law and is reported. Tier
shape belongs to the same check and lives in the Rust lint: a `hub` or `aspect` page `MUST NOT`
carry `## Governed by` without `## Applies to`, and a `component` page `MUST NOT` carry
`## Applies to`. Today the law is section-blind: every `[[wikilink]]` anywhere on a page is an
edge (memory.rs:7468-7585, the one-sided-link rule, WMLINK-002), and the tier shape is enforced
only in Python (scripts/lib/memory_content_precheck.py:864-869, regexes anchored at column 0 and
not fence-aware, plus the librarian detector), never by memgrep. Not yet implemented:
TRDD-F8EIVTSG increment 4; until then memgrep does not conform.

## WM-NOTE — the page / note format

`WM-NOTE-01` **frontmatter** — a page carries YAML frontmatter: `name` (== filename stem),
`description:` (QUOTED — see WM-RCL-02), `ocd:` (Original Creation Date, set once), `lmd:`
(Last Modified Date, bumped on every edit), and `metadata: {node_type: memory, type, tier}`.

`WM-NOTE-02` **type-enum** — `metadata.type` is one of `user | feedback | project | reference`.
For `feedback`/`project` the body `MUST` carry `**Why:**` and `**How to apply:**` lines.

`WM-NOTE-03` **mandatory-notes-section** — `MUST`: every page carries a
`## Notes and lessons learned` section, even when empty — it is the standing landing zone for
a correction lesson.

`WM-NOTE-04` **dates-bump** — `MUST` bump `lmd:` on every edit that changes what the page
ASSERTS; `ocd:` is write-once. A MECHANICAL repair that changes no fact `MUST NOT` bump it — see
WM-MIG-07 for why (ranking tie-breaks on `lmd`, so a format pass would silently reorder the whole
corpus) and for the free audit it buys ("no `lmd` changed" proves the repair really was
mechanical).

`WM-NOTE-06` **footnotes-are-POOLED-under-two-sections** — a page's `[^N]` definitions live
under `# Notes` and `# Lessons Learned` (or `##` equivalents) ONLY, and the render GROUPS
an atom's cited footnotes by WHICH section defines each. So a footnote's meaning comes from its
defining section, not from its number: the same `[^3]` is a note or a lesson depending on where
it is defined. `WM-NOTE-03`'s mandatory `## Notes and lessons learned` is the always-present
landing zone; `# Lessons Learned` is optional. The `# See also` pool is RETIRED (TRDD-F8EIVTSG D9):
a heading of that name is a link section (WM-NOTE-10), a `[^N]:` definition under any link section
is foreign content (WM-LINT-12) whose fixer moves it to the Notes pool, and the render no longer
groups footnotes by a See-also kind (today `SectionKind::SeeAlso`, memory.rs:845-880). Until spec
3.0.0 this clause pooled footnotes under three sections. Not yet implemented: TRDD-F8EIVTSG
increment 3; until then memgrep does not conform.

`WM-NOTE-05` **curated-vs-raw** — a CURATED wiki page (authored via the verbs) is distinct from
a RAW harness buffer note; the corpus discriminator (`is_curated_wiki_page`) decides which
editorial passes apply.

`WM-NOTE-07` **page-layout** — `MUST` (TRDD-F8EIVTSG D3): a curated page reads, top to bottom: the
frontmatter, the `# <name>` title, the atoms, the link sections (`## Applies to`, `## Governed by`,
`## See also`, each at most once, in any order among themselves), `## Superseded`, and last
`## Notes and lessons learned`. A new atom — from `new-mem-atom` with or without `--supersedes`,
and from every verb that splices one into a page — lands ABOVE the earliest of the first
link-section heading, `## Superseded` and the Notes heading; that point is the LAYOUT BOUNDARY.
Implemented for atoms (TRDD-8MVESX28, memgrep 0.3.0): every verb that splices an atom uses the LAYOUT
BOUNDARY (`layout_boundary`, page_layout.rs, computed on the frontmatter-free body), so issue 289 is closed
for a plain `new-mem-atom` too; `merge-mem-topic` puts a RETIRED atom right under an existing
`## Superseded` heading, and a new `## See also` section joins the first link-section heading. Not yet
implemented (TRDD-F8EIVTSG increment 3): the superseded-move fixer still inserts `## Superseded` at the earliest
footer heading, and the trailing lint boundary (WM-NOTE-08) is unchanged; until then those two do not conform.

`WM-NOTE-08` **the-footer-is-two-boundaries-in-three-copies** — `MUST`: this clause records what
memgrep implements today (WM-META-05; behaviour of memgrep 0.2.0, e5cf088; file:lines as of 0.3.0), because the spec never named the
footer although `new-mem-atom`, the lint and the repair gate all key on it.

- FOOTER HEADING: a line whose first non-whitespace character is `#` (any level; a bare `#tag`
  qualifies), outside a fenced code block, whose text after the `#` run — trimmed and lowercased —
  is exactly `applies to`, `governed by` or `see also`, or which contains `notes and lessons
  learned` or `lessons learned`. `## Superseded` is NOT a footer heading. No copy skips the YAML
  frontmatter, so a `# ...` comment line inside it is a heading to all three; a caller that must
  not see it slices the body first (fixers/superseded_move.rs:84-97).
- EARLIEST boundary, the insertion point: the first footer heading. Copy 1, Rust
  `footer_section_line`, page_layout.rs:52-76. Callers: `layout_boundary` (page_layout.rs:220-225),
  `merge-mem-topic`'s retired-atom fallback (mem_merge.rs:274) and the superseded-move fixer
  (fixers/superseded_move.rs:88). Atoms splice at `layout_boundary`: `new-mem-atom` (memory.rs:3006),
  `insert_atom_block` (memory.rs:3118), `merge-mem-topic` (mem_merge.rs:276), `split-mem-topic` (mem_split.rs:276); a new See-also section goes to `link_section_insertion_line` (mem_split.rs:118, mem_reference.rs:111).
- TRAILING boundary, the lint boundary: the start of the maximal run of footer headings at the END
  of the heading list of the page; there is none when the last heading is not a footer heading, so
  a footer-shaped heading mid-page, followed by ordinary content, is an ordinary section
  (janitor#260). Copy 2, Rust `footer_section_trailing_line`, page_layout.rs:104-138, called by lint
  at memory.rs:7927. Copy 3, Python `_footer_heading_line`,
  scripts/lib/memory_content_precheck.py:697-755 with `_is_footer_heading` 677-695, called by
  `repair_defect` at memory_content_precheck.py:881.
- The copies differ: (a) copy 1 is earliest, copies 2 and 3 are trailing, by design; (b) the
  docstring of copy 3 says it mirrors copy 1 but it implements the walk of copy 2 — the comment is
  wrong, the code is right; (c) case folding is ASCII in Rust and Unicode `str.lower` in Python;
  (d) lines are split by Rust `str::lines` and by Python `str.splitlines`, which also splits on
  form feed, vertical tab, U+0085, U+2028 and U+2029; (e) fence tracking is two implementations,
  Rust `fence_step` and `memory_edit_verify.fence_step`; (f) the atom compared against the boundary
  is the parsed atom line in Rust and a raw-line match of `_ATOM_MARKER_PROPS_RE` in Python
  (memory_content_precheck.py:877-886); (g) the heading family is hard-coded a fourth and fifth
  time for `see also` alone, with different matching (mem_reference.rs:61, mem_split.rs:100;
  WM-NOTE-09).

`WM-NOTE-09` **link-sections-today** — `MUST`: this clause records what memgrep implements today
(WM-META-05); TRDD-F8EIVTSG replaces it clause by clause (WM-NOTE-10, WM-CLI-28, WM-CLI-29).

- `## Applies to`, `## Governed by` and `## See also` are a CONVENTION: no Rust code parses the
  bullets inside them. The link graph is section-blind — the lint (memory.rs:7468-7585), the write
  gate (pre_write.rs, `refuse_introduced_one_sided_links`), `links` and `delete-mem-topic` treat
  every `[[wikilink]]` anywhere on a page, in an atom, in prose or in the Notes, as an edge.
- `## See also` is overloaded: a list of `- [[x]]` edges, and a footnote pool (WM-NOTE-06).
- Two Rust implementations add a See-also link, and they differ. `add_see_also_entry`
  (mem_reference.rs:89-121, used by `reference-mem-topic`) matches the heading exactly, appends at
  the END of the section, and is a no-op when `[[x]]` appears anywhere on the page.
  `ensure_see_also_link` (mem_split.rs:87-131, used by `split-mem-topic`, `merge-mem-topic` and
  `migrate-mem-atom --leave-link`) matches any heading CONTAINING `see also`, inserts right after
  the heading, and is a no-op only on an exact `- [[x]]` line. Both create the section before the
  earliest footer heading when it is absent.
- No verb exists to remove a link or a link section, yet `replace-mem-topic` and `update-mem-topic`
  can drop one and no rule polices it (WM-CLI-25). `merge-mem-topic` writes a tombstone template
  with no link sections (mem_merge.rs:339-342) and re-points no page that linked the source.
- Nothing in Rust writes `## Applies to` or `## Governed by`.

`WM-NOTE-10` **link-section-grammar** — `MUST` (TRDD-F8EIVTSG D1): the link sections stay in the
page BODY and memgrep owns their shape; the frontmatter is NOT an edge source (deferred, the owner
may veto). A link section is a heading whose text is exactly `Applies to`, `Governed by` or
`See also` (case-insensitive, any level, outside fenced code, as WM-NOTE-08), running to the next
heading of any level or the end of the page. Its content is blank lines, HTML comments (ignored) and bullets; a bullet is a line that starts with `- ` at the section's left margin, plus its indented continuation lines. A code span names a page only when it holds `[[x]]`, or when its text `x` or `x.md` resolves to a `.md` file in the page's own scope root; any other code span is plain text. A page is OWN-SCOPE when it is a regular file in that root; a symlinked `.md` file there is a published page of another scope. Each bullet takes the first class that matches, in this order:

1. HIDDEN LINK: a code span names an own-scope page x, and the bullet holds no raw `[[x]]` to that same x, even when it holds a raw link to another page. Foreign (WM-LINT-12).
2. EDGE: a raw (not code-spanned) `[[target]]` anywhere in the bullet, continuation lines included; the rest is its annotation. Legal.
3. PLACEHOLDER: exactly `- (none yet)`. Legal.
4. POINTER: a code span names a page that is not own-scope: a code-spanned `[[x]]` whose x resolves to another scope, to a symlinked page or to nothing, or a stem or `x.md` that resolves to a symlinked page. Legal, because a back link from that page would land in another scope's file.
5. SCOPE POINTER: the bullet text matches `(LOCAL|USER|PROJECT)[ -]scope`, case-insensitive. Legal.
6. Anything else is foreign (WM-LINT-12): a file or glob reference, a `TRDD-<id8>` reference, a bootstrap placeholder, other link-less text.

A line that is not a bullet is foreign too: an unbulleted line that holds a raw `[[target]]`, a prose paragraph, an atom marker block, a `[^N]:` footnote definition. An empty section is legal.
ONE Rust parser owns the
footer boundaries (WM-NOTE-08) and the link sections; the Python boundary copy and the second
See-also implementation (WM-NOTE-09) are removed.
Increment 2 (TRDD-8MVESX28, memgrep 0.3.0) moved the footer boundary scanners into page_layout.rs. Not yet implemented: removal of the Python boundary copy (TRDD-F8EIVTSG increment 3), the second See-also implementation (increment 4, link-mem-topics replaces both), the bullet grammar and WM-LINT-12; until then memgrep does not
conform.

## WM-ATOM — the atom model

`WM-ATOM-01` **atom-is-one-fact** — an ATOM is one findable unit of knowledge on a page,
addressed by a stable `^name`. One atom = one fact; an atom too long to be one fact is a
WM-LINT `oversized-atom` defect and a decomposition (WM-MIG / atomize) candidate.

`WM-ATOM-02` **grammar** — an atom marker is:

<!-- @spec:atom-grammar v1 — authoritative -->
```text
^<name> [desc:"<quoted prose ≤200 chars>", keywords:"<key_phrase> …", ocd:<date>, lmd:<date>, status:<valid|superseded>, superseded-by:<lesson-id>]
```

`WM-ATOM-02a` **the-marker-is-LINE-ANCHORED-so-documenting-the-grammar-is-not-using-it** —
`MUST`: an atom marker is recognised only at the FIRST NON-WHITESPACE position of its line (indent
allowed), by the PARSER and the lint alike. A marker is a BLOCK property: it OPENS the block, so
mid-line text is prose ABOUT the grammar, never an atom. Scanning the whole line instead makes
every page that documents the syntax declare atoms — measured 2026-07-28, the four USER-scope
`wikimem-atom-block-properties*` pages put `` `^id [key: value, …]` `` in backticks and the index
held **13 phantom atoms** from it, four sharing the id `memory-DY12UB04`, a WM-ATOM-06 collision no
author wrote. The corpus that EXPLAINS the tool must not be the corpus the tool corrupts. Anchoring
is also what makes the parser and the lint ONE grammar (WM-ATOM-07): the lint's marker checks were
already anchored, so the two disagreed about what an atom is — and the parser's answer is the one
that reaches the index.

`WM-ATOM-03` **desc-is-quoted** — `MUST`: a non-slug `desc:` value is DOUBLE-QUOTED. An
unquoted prose desc breaks grep and the in-body filter (a WM-LINT `unquoted-desc` defect); a
clean legacy snake_case slug is grandfathered.

`WM-ATOM-04` **keywords-is-the-recall-surface** — `keywords:` carries the phrases a future
session will SEARCH with (the symptom), usually NOT the words the atom's prose uses. A **comma**
splits fields, **quotes** delimit the keywords value, a **space** splits the key-phrases within
it — so each is an `underscore_joined` key-phrase, never shredded. No keywords ⇒ no recall ⇒
the atom does not exist.

`WM-ATOM-05` **status-default-valid** — an atom's `status:` is `valid` unless explicitly
retired; a `superseded` atom carries `superseded-by:<lesson-id>` and is history — never applied,
follow the pointer. `status:` is emitted only when not the default (backward-compatible; old
pages parse unchanged).

`WM-ATOM-05a` **a-retirement-MUST-be-READ-BACK-and-MARKED** — `MUST`: `status:`/`superseded-by:`
are parsed into the atom, stored in the index (`atoms.status`, `atoms.superseded_by`), and shown
on **every surface an agent reads before acting** — the ranked listing row AND the `recall <id>`
second hop — as `[SUPERSEDED → <id>]` (or `[SUPERSEDED]` with no pointer). One renderer serves
lessons and atoms, because a retired element that prints like a live one gets applied as current
knowledge, which is the single failure `status:` exists to prevent.

Two defaults are SAFETY properties, not tidiness: an absent or unrecognised `status:` reads
`valid` (so one typo cannot retire a live fact), and the `superseeded` / `superseeded-by`
misspellings are ACCEPTED on read (so one doubled `e` cannot resurrect a retired one as
guidance). Write only the canonical spelling.

A retired atom `MUST` stay findable — that is why it is retired rather than deleted — so `status`
is deliberately absent from `atoms_fts`. Until this rule, `--retire-atom` WROTE both fields and
nothing ever read them: the retirement was invisible and "show me the retired atoms" had no
answer. A field with a writer and no reader is indistinguishable from an unimplemented one.

`WM-ATOM-06` **id-is-stable-corpus-wide** — an atom's `^name` / lesson `id:` is stable and
unique corpus-wide; page-local `[^N]` footnote numbers renumber, so only the `id` is a durable
reference. Corpus-uniqueness is what makes a BARE id a sufficient retrieval key (WM-RCL-07), so
a duplicate id is a WM-LINT **CRITICAL**, not a nit.

`WM-ATOM-07` **the-parser-drops-silently-so-lint-MUST-mirror-its-drop-branches** — `MUST`: for
every branch on which the props parser DISCARDS input, the linter carries a check that fires on
exactly that input — no more, no less.

The props parser skips a comma-segment that has no `:` and one whose key is empty. Both are
silent: nothing warns, and the page still looks well-formed. The natural hand-authored
`keywords: a phrase, another phrase` therefore keeps `['a','phrase']` and **deletes every phrase
after the first comma** — i.e. it deletes most of the recall surface (WM-ATOM-04) while the page
reads as correct. Measured on the frozen benchmark corpus, repairing exactly this moved hit@1
from **21.7% to 95.7%**.

The generalisable rule: **a parser with a silent `continue` is a data-loss engine, and the only
FP-free detector of that loss is the parser's own drop condition.** A lint written from the
FORMAT's prose instead ("keywords should be underscore-joined") is a style opinion that both
misses real losses and fires on legitimate input; a lint written from the PARSER's branches is a
proof. So the check is derived from the code that drops, and a test pins the two together
(`test_dropped_props_matches_what_the_parser_actually_loses`).

`WM-ATOM-08` **allocate-identifiers-against-the-RAW-text, not the parsed tree** — `MUST`: when
allocating a new page-local label (the next `[^N]`), take the maximum over labels found by BOTH
the parsed tree AND a raw scan of the source.

Same law as WM-ATOM-07 seen from the WRITE side. A markdown parser materialises a footnote node
only for a BALANCED ref+def pair, so an unbalanced label — precisely the defect the linter exists
to catch — is INVISIBLE to the parsed tree. Allocating from the parsed maximum therefore hands out
a label that already exists in the file, silently merging a new lesson into a broken one. The
integrity check has the same blind spot for the same reason, which is why it re-scans the raw text
rather than reading the parser's output.

**Generalisable form: wherever a tool both READS through a parser and WRITES new identifiers, the
parser's blind spots become the writer's collision domain.** Allocate against the raw source.

`WM-ATOM-09` **spec-stage-atoms-cite-their-TRDDs** — an atom MAY describe a SPEC that is not
implemented yet; a design that exists only in a closed card is a design the next session
re-derives. But a spec-stage atom `MUST` name the TRDD(s) currently created **and approved** to
implement it, so a reader can always tell "decided" from "built" and can reach the work in
flight. An atom stating unimplemented behaviour with no TRDD citation is a lint target: it
reads as description of the running system and will be trusted as such.

`WM-ATOM-10` **implementation-supersedes-the-spec-atom** — when the work lands, the spec-stage
atom is SUPERSEDED (never rewritten in place, never deleted) by an atom describing the ACTUAL
implementation, via the WM-LES-06 `--supersedes` protocol. The completed TRDD ids travel DOWN
with the superseded body — they belong to the historical claim, not the current one — and the
new atom links back to the superseding lesson. So a page reads, top to bottom: what the system
does now, then what was specified and by which cards it was delivered.

Rationale: the two states have opposite failure modes. A spec-stage atom that never gets
superseded silently becomes a lie about the running system; an implementation atom that
discards its TRDD history destroys the provenance chain
(`memory.commits` → `memory.trdd` → `implementation-commits` → `git show`) that the conflict
pass needs to distinguish a FALSE memory from a SUPERSEDED one. Citing forward while
unimplemented and demoting the citation on landing preserves both.

## WM-LES — the lesson form + the supersession protocol

`WM-LES-01` **lesson-is-an-atom-and-a-guardrail** — a `[^N]:` footnote whose bracketed metadata
block is the lesson's ADDRESS, followed by prose in the mandatory three-part form:

<!-- @spec:lesson-grammar v1 — authoritative -->
```text
[^N]: [id:ATOM-xxxx-xxxx, status:valid|superseded, superseded-by:ATOM-xxxx-xxxx, keywords:"<key_phrase> …", ocd:<date>, lmd:<date>] DO NOT <X>, BECAUSE <why>. DO <Y> instead.
```

`WM-LES-02` **required-metadata** — `id`, `status`, `keywords`, `ocd`, `lmd` REQUIRED;
`superseded-by` when superseded. Missing keywords ⇒ the lesson is unrecallable.

`WM-LES-03` **three-parts-all-present** — `MUST`: `DO NOT <X>` (the act about to be repeated),
`BECAUSE <why>` (the reason — without it the lesson cannot stop the repeat), `DO <Y> instead`
(the exit). One lesson = one mistake, ≤3 lines / ~40 words. Chronology/evidence go in the page
BODY or a TRDD, never the lesson.

`WM-LES-04` **body-required** — `MUST`: a `[^N]:` header has prose AFTER the `]` metadata
block. A metadata-only lesson is invisible to `memgrep find --only-notes` (a WM-LINT
`empty-lesson-body` defect).

`WM-LES-05` **correction-is-supersession** — `MUST`: correcting a WRONG fact is a supersession,
NEVER a delete or an overwrite and NEVER a `-v2` duplicate page. Run `memgrep add-lesson
--supersedes --atom <id>` FIRST — it embeds the atom's CURRENT body verbatim as
`SUPERSEDED BODY: <old>` and records the WHY as a dated lesson — THEN clean the atom's body to
the new truth, keeping the SAME id.

`WM-LES-06` **never-delete-only-relocate** — `MUST`: knowledge is never deleted, only
superseded (demoted to a dated guardrail) or relocated (moved to its owner page with a link
left behind). Only a pure typo / formatting slip is edited in place. The sole deletions
permitted are a page memgrep can no longer PARSE (repaired, not lost) and the structural
removal of a page whose atoms all migrated away.

`WM-LES-07` **superseded-carries-its-body** — `MUST`: a lesson whose text supersedes an atom
contains the literal `SUPERSEDED BODY:` marker carrying the verbatim old atom body. A
supersession without it is a WM-LINT `superseded-without-body` defect AND a WM-LES-06 violation.

`WM-LES-09` **supersession-is-not-a-lesson** — `MUST`: an atom carries an UNBOUNDED chain of
superseded versions, and a superseded version `MAY` have no lesson attached. A lesson records
that something WENT WRONG; when an implementation simply lands as designed, or a fact is
refined, nothing went wrong and there is nothing to guard against. The correct act is then:
update the atom body to the new truth and demote the previous body to a dated superseded
version beneath it — a CHANGELOG entry, not a guardrail. Forcing a lesson here manufactures a
fake mistake and pollutes the guardrail surface, which is read as "things to not repeat".

`WM-LES-10` **every-substantive-change-supersedes** — `MUST`: every change to an atom's meaning
creates a superseded version. The ONLY edit-in-place exception is a pure typo / formatting slip
that changes no fact (WM-LES-06). "I only added a clause" is not an exception: an added clause
changes what the atom asserts, and a reader who acted on the old assertion has no way to see it
ever differed. The chain — newest truth on top, each prior body dated beneath it — is the
atom's history, and it is the only record of WHEN a fact became true.

> **TOOLING GAP CLOSED (2026-08-14, TRDD-3PWQK8NM):** `add-atom --supersedes <ID>` (WM-CLI-13)
> now implements the lesson-free path — a clean update records its chain without fabricating a
> lesson. `add-lesson --supersedes` remains the path when the supersession DOES record a mistake.

`WM-LES-08` **lessons-travel-with-their-atom** — an atom's dated superseded-lessons ARE its
changelog; on a WM-MIG move they TRAVEL with the atom (with the references they use), except a
reference also cited by another atom, which stays and is copied.

## WM-RCL — the recall protocol

`WM-RCL-01` **index-by-the-question-not-the-answer** — `MUST` (the load-bearing law): a note is
found from the SYMPTOM, not the solution. `description`/`title`/`tags` and atom/lesson
`keywords` carry the words a future session will have when the problem RECURS — the user's
words, the error text, the symptom — NOT the jargon of the fix. Recall is two-hop: a symptom
query lands on the note; the note's BODY gives the answer.

`WM-RCL-02` **recall-surface-is-ranked** — `memgrep recall` ranks on `description + title +
tags` ONLY; the fix's jargon in the body does not surface the note. This is WHY WM-ATOM-03 /
WM-ATOM-04 / WM-LES-02 make the symptom the mandatory quoted/keyword field.

`WM-RCL-03` **recall-before-acting** — before debugging a recurring problem, making a design
decision, or acting on a recurring alert, an agent RECALLS first ("have we hit this before?")
across the three scope roots, most-specific first.

`WM-RCL-04` **lessons-are-part-of-the-memory** — reading any memory means also reading its
`[^N]` lessons. A recalled note without its guardrails is half a memory. They arrive with the
SECOND HOP (`WM-RCL-07`), which resolves and appends them; they are NOT attached to every
search hit. "Read the notes" therefore means *take the hop on the note you chose*, not *skim
whatever the search dumped*.

`WM-RCL-06` **layered-output** — `MUST`: `recall`/`find` accept `--output basic|medium|full`
and **default to `basic`**.

| layer | prints per hit | lessons | keywords |
|---|---|---|---|
| `basic` (default) | ONE row: `<lmd>⇥<locator>⇥<description>`, TAB-separated fixed columns. The locator is the bare ATOM ID for an atom hit and the page's `name:` IDENTITY for a page hit — never a path (WM-RCL-06b). An absent date prints `-`, never empty, so a column never shifts | no | no |
| `medium` | that row + the atom's BODY. A page hit has no body of its own, so medium equals basic there | no | no |
| `full` | the rich record: `<path>#<atom-id> — <description>`, the SCORE, body, lessons, see-also | yes | yes |

`--with-keywords` / `--with-notes` add ONE dimension without leaving the lean layer, and an
explicit flag always overrides the layer's default. `full` is a DEBUGGING layer, not a
richer default.

`WM-RCL-06a` **the-score-is-observable-on-full** — `MUST`: `full` prints each hit's numeric score
(`⇥score: <n>`), and the lean layers `MUST NOT`. A ranking nobody can see cannot be debugged:
two results printed in order are identical on screen whether the first WON on score or merely
arrived first and survived the tie-break. That ambiguity is not hypothetical — it produced a
wrong conclusion in this project, where a probe read as "the keyphrase ranks higher" was in fact
scoring EQUAL and being ordered by the tie-break, concealing the inert-migration bug (WM-SCORE-04)
for a whole pass. It also makes WM-SCORE-05's tiers falsifiable from the CLI: an exact-keyword hit
must print ~1000, a loose-word one single digits.

The lean prohibition is equally load-bearing: their row shape is a promised parse contract
(WM-RCL-06), so an extra line there breaks every `cut -f2` consumer to help nobody — an agent
choosing a hop target reads the description, not the arithmetic behind it.

`WM-RCL-06b` **no-locator-is-ever-a-path** — `MUST`: a lean row's locator is an identity (atom id,
or a page's `name:`), never a filesystem path. A path is the single most expensive field the layer
can print, and it is the field the layer exists to remove.

Measured on both live corpora, 40 on-topic queries each: PAGE rows are **35–39% of all result
rows** and their absolute paths cost **~90 tokens apiece** — ~80–110 tokens per query, comparable
to the entire per-query budget WM-BENCH reports. The atom row was given a bare id for exactly this
reason; the page row was simply never given the same treatment, so the cheap layer went on paying
full price for a third of its output.

The identity is the page's declared `name:` (alias `topic:`), NOT the file stem. They disagree on
~3% of the live corpus, and on precisely those pages the stem is the identity the wiki does NOT
link by (WM-WIKI resolves `[[name]]` through `name:`) — printing it would hand those pages a
SECOND address. The stem remains the fallback when no `name:` is declared, and the path the last
resort, so a row can never print an empty locator and shift its own columns.

The walk and the index `MUST` resolve this identity identically (the walk via `page_identity`, the
index via the `topic` column `topic_of` already wrote). Two resolvers that disagree would make a
page's printed address depend on whether an index happened to be fresh — a divergence invisible in
either output alone.

`WM-RCL-07` **exact-id-second-hop** — `MUST`: `memgrep recall <ATOM-ID>` is an EXACT lookup
returning that one atom in full. A whitespace-free query is tried as an id first; when no atom
carries it, the query `MUST` fall through to the ordinary symptom search — a one-word symptom
query is indistinguishable from an id by shape alone, so the shortcut may never swallow one.

`WM-RCL-07a` **every-printed-locator-is-a-key** — `MUST`: whatever a lean row prints as its
locator has to RETRIEVE the thing it names. So `recall <page-name>` is an exact page lookup too,
tried after the atom id (an atom id is corpus-unique by construction, a page name only unique
within a scope, so the stronger key goes first) and falling through to the symptom search on a
miss, exactly as -07 requires.

Without this the two locator kinds would print in the SAME column with DIFFERENT meanings — one an
exact lookup, the other a search string that usually ranks its own page first. Indistinguishable on
screen, they would silently teach an agent to trust a key that works until the day it does not,
which is a worse failure than the path this layer removed.

`WM-RCL-08` **retrieval-cost-is-end-to-end** — cost is `tokens(search output) + tokens(the hop
it forces)`. `cost(basic) = N × row + 1 × atom` beats `cost(full) = N × everything` for every
`N > 1`, and the gap widens with `N`. A per-call measure would flatter `basic` and hide the hop,
so conformance is measured END-TO-END by `scripts/wikimem_bench.py` against a FROZEN fixture
corpus and a committed baseline (`tests/wikimem_bench/baseline.json`). A change `MUST NOT`
reduce accuracy or raise token cost beyond tolerance. Measured at the layer's introduction:
**441.4 → 247.0 mean tokens/query (−44%) at identical hit@1/hit@3/hit@10/MRR.**

`WM-RCL-05` **write-after-solving** — after solving a non-trivial problem or making a decision
not derivable from the code, capture it into the page that OWNS the subject (RECALL first, so
you UPDATE rather than duplicate).

## WM-SCORE — the ranking contract

`WM-SCORE-01` **rank-atoms-alongside-pages** — the ranked unit is the ATOM, interleaved with
PAGE hits by score. A page is a navigation surface; an atom is the fact. Ranking only pages
forces the reader to re-find the fact inside the page they were handed.

`WM-SCORE-02` **surface-is-the-symptom-fields** — ranking reads `description + title + tags`
(page) and `keywords` (atom) — the fields WM-RCL-01 requires to carry the symptom. The body is a
FALLBACK surface only.

`WM-SCORE-03` **precision-first** — if ANY candidate matched the symptom surface, ONLY
surface-matchers are returned; body-only matches surface exclusively when nothing matched the
surface. (This applies to symptom `recall`; a `find` row has already passed the `+`/`-` gate and
is kept unconditionally — a `+mandatory`-only query legitimately scores zero optional hits.)

`WM-SCORE-04` **keyphrases-are-atomic** — `MUST`: a multi-word key-phrase is ONE token, in the
stored surface AND in the query. Searching `"lossless migration"` is a DIFFERENT query from
searching `lossless` + `migration`, and the engine `MUST` be able to tell them apart.

This is violated by the obvious tokenizer. Splitting a query on `!c.is_alphanumeric()` makes `_`
a separator, so an `underscore_joined` phrase is shredded back into loose words *before scoring
begins* — after which an atom declaring `lossless_migration` and one declaring `lossless
migration` are indistinguishable, and the winner falls through to whatever the stable sort's
input order happens to be (alphabetical path order). Storing phrases atomically is therefore
necessary but **not sufficient**: a corpus-wide phrase migration is INERT until the scorer stops
destroying the query's phrase structure. Both halves ship together or neither is real.

`WM-SCORE-05` **tiered-match** — the score is TIERED, not a flat hit count: exact keyword-token
match ≫ contiguous phrase inside a keyword ≫ all query words present ≫ some present. A flat
"how many query words appear anywhere in the concatenated surface" gives a phrase and its
shredded words the identical score, which is WM-SCORE-04's failure expressed as arithmetic.

`WM-SCORE-06` **token-aware-matching** — `MUST NOT` rank on raw substring containment: `cat`
matching `concatenate` is a false hit that a substring scorer cannot distinguish from a real one.

`WM-SCORE-07` **rarity-weighting** — a distinctive phrase outranks a common word rather than
counting the same.

`WM-SCORE-08` **tie-breaks** — `score desc → lmd desc → path`. `path` is retained LAST purely for
determinism; dateless elements sort last. `--order asc` flips the SCORE only: "least relevant
first" must not also mean "oldest first", or the two keys fight.

Anything is better here than falling through to path order. A stable sort with no second key
orders equal scores ALPHABETICALLY, which is the least meaningful ordering available for
memories — and it is what decided the probe that made a corpus-wide phrase migration look
effective when it was inert (WM-SCORE-04).

`WM-SCORE-08a` **the-deferred-keys, and why they stay deferred** — an earlier revision of -08
specified `score desc → upward cross-layer in-degree desc → tier rank → lmd desc → path`. The two
extra keys are **NOT implemented**, and the reason is measured rather than pragmatic: **a tiered
scorer does not produce rank-1 ties**, so a key placed after `score` has almost nothing left to
decide.

Measured over four corpora (the conformant fixture + all three live scopes), one query per
declared keyphrase, which is how a symptom query is actually shaped:

| query form | queries | rank-1 ties |
|---|---|---|
| the exact declared keyphrase | 203 | **0** |
| the keyphrase minus one word (a half-remembered symptom) | 201 | **1** |

The exact-keyword tier (`W_EXACT_KEYWORD`) is claimed by exactly ONE atom, so it decides rank 1
outright; ties survive only in the TAIL, where 74–100% of queries do have them and where the
two-hop contract (WM-RCL) means nobody looks — the agent hops on rank 1. So the in-degree key
would need a links table the index does not have (WM-IDX stores files/memories/notes/atoms), i.e.
a schema migration and a per-reindex graph build, to change the answer for ~0.5% of queries.

**Trigger to revisit** (do not build it before one of these is TRUE): rank-1 ties exceed ~5% of
on-topic queries, or the scorer stops being tiered, or a links table lands for another reason
(WM-LINT's LINK LAW check computes the same edges today and would make the key nearly free).

`WM-SCORE-08b` **the-authority-signal, if it is ever needed** — the honest one is *upward
cross-layer in-links*: the only structurally unreciprocatable edge (WM-SCORE-09 measures why raw
in-degree is not), with declared `tier:` as the dense fallback — sparse-but-strong first, dense
second. `lmd` must never rank ahead of either: it is day-granular and ANY edit bumps it, so a typo
fix would permanently promote a page — the signal is corruptible by activity unrelated to
importance (which is why WM-MIG-07 forbids a mechanical repair from touching it). `tier:` is
DECLARED rather than derived, is present on ~98% of pages, and cannot be inflated by editing.

`WM-SCORE-09` **do-NOT-use-pagerank-or-raw-in-degree** — `MUST NOT`. This is a MEASURED refusal,
not a preference, and it follows from the corpus's own laws rather than from any defect in it.

The LINK LAW (WM-WIKI) makes every within-layer link bidirectional, and WM-SCOPE forbids
downward links, so a cross-layer edge can never be reciprocated. The result is a graph that is
*almost entirely undirected*:

| corpus | reciprocated edges | corr(out-degree, in-degree) |
|---|---|---|
| PROJECT (34 pages) | 56/65 — 86% | **+0.88** |
| USER (88 pages) | 170/193 — 88% | **+0.95** |

Mean in-degree equals mean out-degree exactly. So a page that links OUT to twenty pages receives
twenty links BACK: **in-degree measures chattiness, not importance.** And PageRank over an
undirected graph is provably proportional to degree — so classic PageRank would reproduce the
same wrong signal at far greater cost.

The honest link-authority signal is therefore the *unreciprocatable* edge: **cross-layer UPWARD
in-links** (22 in the measured corpus — sparse, so it fires rarely, but it means something when
it does), with declared `tier:` as the dense fallback. Sparse-but-strong first, dense second.

**Transferable form of this law:** in any corpus whose links are made symmetric by a rule,
link-count centrality is degenerate. Before adopting a graph-centrality ranking, MEASURE
reciprocity and the out/in correlation; if reciprocity is high, the metric is measuring how much
each node TALKS, and you need a signal the symmetry rule cannot manufacture.

## WM-IDX — the index contract

`WM-IDX-01` **the-index-is-an-accelerator-never-an-authority** — `MUST`: index-backed results
are byte-identical to walk-backed results, and when the index is not FRESH the engine walks.
Correctness never depends on the index being up to date; only speed does. (A test pins the
equality: `reindex_then_recall_via_index_matches_walk`.)

`WM-IDX-02` **freshness-is-a-path-SET-plus-a-per-file-identity** — the index is fresh iff ALL
hold: the DB opens; its schema version is current (WM-IDX-09); the ledger is non-empty; EVERY
live file's identity is UNCHANGED against its ledger row; and the on-disk path SET is EXACTLY
EQUAL to the ledger's. The SET half catches an ADD or a REMOVE (a new untracked file, a deleted
one still recorded, a symlink appearing or disappearing); the identity half catches an EDIT. A
coarse "is the DB newer than the directory" timestamp catches neither reliably.

`WM-IDX-02a` **file-identity-prefers-a-content-hash-over-mtime** — inside a git work tree the
identity is the **git blob sha** (`git hash-object`); elsewhere it falls back to
`(size, mtime_ns)`. Two reasons, both load-bearing:

- a content hash is **move-invariant**, so a file that is `git mv`-ed between lifecycle folders is
  recognised as the same content at a new path — the SET half reports the move, the identity half
  correctly reports "unchanged", and only the moved entry is re-parsed instead of the corpus;
- the mtime fallback is **nanosecond**, never second-precision, because two writes inside one
  second are ordinary and a second-granular stamp silently misses the second one.

`WM-IDX-09` **freshness-MUST-be-schema-version-gated** — a DB at an OLDER schema is ALWAYS stale,
irrespective of its ledger.

This is not tidiness, it is a correctness gate. A pre-migration DB is perfectly consistent *with
respect to its own ledger*, so an unversioned freshness check calls it fresh — and it then answers
queries from tables that do not yet have the newer columns, silently returning ZERO results for a
whole class of element until someone happens to reindex. Version-gating converts that silent wrong
answer into a walk, which is merely slower.

`WM-IDX-10` **migrations-are-forward-only-transactional-and-validated-before-commit** — the schema
carries a version; migrations are ADDITIVE and APPEND-ONLY; each step runs inside a single
`BEGIN IMMEDIATE` transaction, is validated IN FULL before it commits, and rolls back on any
failure. A DB stamped with a version NEWER than the running binary understands is REFUSED, never
migrated backwards. Where a structure cannot be altered in place (an FTS column set), the
migration drops, recreates, rebuilds it, and CLEARS the file ledger so the corpus is force-reparsed
to backfill — i.e. it pays a full reparse rather than leaving a half-populated column.

`WM-IDX-11` **validate-then-repair-then-nuke, in that order** — the index is a PURE DERIVED CACHE,
which is what makes destroying it a legitimate repair. On any validation failure: first attempt the
cheap in-place repair (rebuild every derived/FTS structure from its content table, which is ground
truth); only if that still fails, delete the DB and its sidecars and rebuild from scratch.

Validation is a fixed set of independent checks — file-level integrity, base-table column shape,
derived-table column shape, derived-vs-content parity, referential integrity (no child row pointing
at a vanished parent), and the version stamp — and each failure carries a **stable issue code** so
an external monitor can act on a specific defect rather than on a string.

`WM-IDX-12` **a-self-healing-component-MUST-log-the-repair-EVENT** — `MUST`: every self-heal
appends one capped line (`<epoch> <stage> <why>`) to a ledger a monitor can read.

The reason is the whole point and generalises far beyond an index: **a component that silently
repairs itself makes the broken STATE unobservable.** If corruption recurs daily and open() fixes
it every time, no snapshot of the system is ever wrong, so nothing can ever detect the recurrence
— the only observable is the *event* of repair. A self-healing component without a repair log is
therefore strictly less debuggable than one that simply fails.

`WM-IDX-13` **the-tool's-own-outputs-are-NOT-corpus** — generated index/report artefacts that live
in the corpus directory (a generated index doc, a detector's `*-proposed.md` report) `MUST` be
excluded from ranking, not merely un-indexed as elements. Observed while dogfooding: the
librarian's own reorganisation REPORT outranked every real note for a reorganisation-symptom query,
because a report about a topic is lexically the densest document about that topic. A tool that
ranks its own output will always rank it first.

`WM-IDX-14` **concurrency-is-assumed, not exceptional** — the index is opened concurrently by a
prompt-time hook, a background detector, and an agent mid-reindex. It therefore runs in WAL mode
with a bounded busy-timeout, so contention degrades to a wait instead of a spurious failure. The
sidecar directory writes its own ignore-file on first use, so a derived cache can never be
committed by someone who did not know it existed.

`WM-IDX-03` **stat-MUST-follow-symlinks** — `MUST NOT` compute the per-file signature with a
non-following stat. A following stat records the TARGET's size/mtime, so editing a published
page invalidates every view that links to it. Switching to `symlink_metadata` would freeze each
published page's signature at the LINK's own mtime, and the index would then serve stale content
forever **with nothing reporting it** — the worst failure class available, because it is
indistinguishable from correct operation.

`WM-IDX-04` **walkers-MUST-accept-a-symlinked-FILE** — a directory walker filtering on
`entry.file_type().is_file()` sees the LINK's own type, so a symlinked page is SILENTLY SKIPPED:
present on disk, absent from every search. Accept an entry whose FOLLOWING `metadata()` reports a
file. `MUST NOT` reach for the walker's `follow_links(true)` instead — that also traverses
DIRECTORY symlinks, inviting cycles and silent recursion into unrelated trees, to buy something
not needed.

`WM-IDX-05` **reindex-the-scope-ROOT-not-the-file's-parent** — an incremental reindex triggered
by a write resolves the SCOPE ROOT the page was reached through, not `path.parent()`. A page in a
subdirectory of a root otherwise never refreshes that root's index.

`WM-IDX-06` **the-view-IS-the-boundary** — `MUST`: indexing, link resolution and lint operate on
the search ROOTS AS GIVEN, never on a resolved target's neighbourhood. Any code that derives a
page set from a file's own location — `parent()`, or `canonicalize()` then scan siblings — lands
in the target's real directory and sees everything there, which silently converts a scoped view
into full disclosure. Cross-root dedupe therefore keys the visited set on the canonical path but
PASSES THE RAW PATH to the visitor, so the view survives the deduplication.

`WM-IDX-07` **schema-version-and-forward-migration** — the index carries a schema version;
migrations are ADDITIVE (`ALTER TABLE … ADD COLUMN`) and every query TOLERATES a pre-migration DB
by returning empty rather than erroring. A hard failure on an old index turns a cache into a
liability.

`WM-IDX-07a` **a-migration-that-adds-a-column-MUST-clear-the-LEDGER** — `MUST`: an `ADD COLUMN`
step ends by emptying the change-detection ledger. The column arrives EMPTY and only a re-parse
can fill it, but every source file is byte-identical, so an incremental reindex skips them all and
the column stays NULL forever — the field then reads as its default on exactly the corpora that
already had real values. The test for such a migration `MUST` assert the re-parse actually
happened (a non-zero changed count on an unchanged corpus), not merely that the value is present:
on a DB that never lost the value, the value-only assertion passes without the migration working.

`WM-IDX-07c` **prune-the-CONTENT-rows-too-not-only-the-LEDGER** — `MUST`: a reindex deletes every
`memories` row whose path is not in the on-disk set for that root, not merely the ledger entries
it can still account for. `path` is the CALLER'S SPELLING (absolute vs relative vs `…/./x.md`),
not a canonical identity, so one file can hold two keys — and WM-IDX-07a's ledger reset leaves the
ledger-driven prune with nothing to match, so the previous spelling's rows become unreachable and
permanent. Measured on this repo's PROJECT scope: **70 memory rows for 35 files**, so every
index-backed recall returned every element TWICE — halving `--top N` and doubling the token cost
of the primary read path. `is_fresh` compares the LEDGER (which was correct), so the health check
reported the index healthy throughout: an index can be duplicated and fresh at the same time.

`WM-IDX-07b` **a-shipped-schema-version-is-IMMUTABLE** — `MUST NOT` edit or renumber a shipped
migration step; new work is a NEW version. A DB that already recorded version N skips an amended
step N forever, so the change reaches exactly the corpora that never needed it and never reaches
the ones that did — and rebuilding the binary does not help, because the version says "already
migrated".

`WM-IDX-08` **routing-writes-through-the-tool-buys-LATENCY-not-CORRECTNESS** — the freshness
check (WM-IDX-02) is what makes correctness independent of the writer. Routing a mutation through
the tool buys an immediate targeted reindex instead of waiting for the next query's freshness
check — a real gain, since that check runs per-query and a full reindex is the expensive path —
but it `MUST NOT` be presented as the thing that makes the system safe. Any agent can bypass the
verbs with a raw edit tool, so a background repair chore is the safety net, and **correctness may
never DEPEND on the safety net.**

`WM-IDX-15` **the-index-block-lists-root-topics-only** — `MUST` (TRDD-F8EIVTSG D10, GitHub #328 option
(b); owner decision, verbatim: "(b) Root topics only (Recommended)"): the generated wikimem index block in
the project CLAUDE.md (the JANITOR-WIKIMEM-INDEX-START and -END fence, written by
scripts/lib/repomap/claudemd_slim.py) lists ROOT topics only, so it changes only when a root topic
is added, renamed or re-described, never because a page beneath one changed. A ROOT topic is a
top-level grouping of the block: the overview page, and each hub page (hub grouping) or each
distinct `metadata.topic` value (topic grouping). Pages beneath a root topic, and the unclaimed
pages the block files under "Other topics", are not listed; `memgrep overview` and `memgrep recall`
reach them. Today the block lists every page — each hub with the pages it links, then every
unclaimed page (claudemd_slim.py:184-283) — so it changes whenever PROJECT memory changes. Not yet
implemented: TRDD-F8EIVTSG increment 5; until then memgrep does not conform.

`WM-SCORE-10` **the-ordering-and-date-flags** — `recall`/`find` also carry `--sort score|ocd|lmd`
(default `score`), `--order asc|desc` (default `desc`), and `--since`/`--until` over
`--date-field ocd|lmd` (default `lmd`). Two null-handling rules, both deliberate:

- an element with NO date in the chosen field sorts **LAST** under `--sort ocd|lmd`, in BOTH
  directions — a dateless element has no place on a timeline, so `--order asc` must not promote it
  to first;
- when EITHER range bound is set, an element with no date in that field is **EXCLUDED** — a
  missing date cannot be proven in-range, and silently keeping it would make `--since` mean
  "since, plus anything undated".

`WM-SCORE-11` **`find` and `recall` are DIFFERENT scorers, on purpose** — `find` rows have already
passed the `+`/`-` gate, so: there is NO precision-first suppression (a `+mandatory`-only query
legitimately scores zero OPTIONAL hits and is still a real result), and its searchable surface is
`title + summary + tags + body` TOGETHER rather than recall's surface-then-body-fallback. Stating
this because the two verbs look interchangeable and are not: a query moved from one to the other
can legitimately return a different set, and that is not a bug in either.

`WM-SCORE-12` **stopwords-are-a-fixed-English-list** — the query tokenizer drops a hardcoded
English stopword list. A non-English symptom query gets no stopword benefit, and a query made
ENTIRELY of stopwords is REFUSED rather than silently matching everything.

## WM-BENCH — the tools are MEASURED, not asserted

`WM-BENCH-00` **FOUR numbers steer this system** — `MUST`: development of the wikimem tools is
guided by four measured quantities, not by opinion about them. Two describe RETRIEVAL (what it
costs an agent to find a fact) and two describe the WRITE GATE (whether the linter can be
trusted). Every one has a committed baseline and a regression gate; a change that moves any of
them the wrong way is a regression whether or not it was intended.

| # | number | question it answers | instrument |
|---|---|---|---|
| 1 | **accuracy** | does the agent get the EXACT element it was looking for, and at what rank? (`hit@1/3/10`, MRR) | `scripts/wikimem_bench.py` |
| 2 | **end-to-end tokens** | what does it COST to find that element *and obtain it* — search output **plus** the follow-up read it forces | `scripts/wikimem_bench.py` |
| 3 | **lint false positives** | how often does the gate block a page that is CORRECT? | `scripts/wikimem_lint_bench.py` |
| 4 | **lint false negatives** | how often does the gate pass a page that is BROKEN? | `scripts/wikimem_lint_bench.py` |

They are four because they trade against each other and a single number hides the trade. Accuracy
alone is bought by printing more; token cost alone is bought by printing less; an FP-free linter is
bought by checking nothing; an FN-free one by flagging everything. **Only the four together
describe the system**, and each pair is measured on ONE instrument so the trade inside it is
visible in a single run.

`WM-BENCH-08` **what 0% FP and 0% FN can HONESTLY mean** — `MUST NOT` claim either without
naming what it is relative to:

- **0% false positives is achievable in the ABSOLUTE**, and is already required by WM-LINT-01.
  It holds because every check is derived from the PARSER's own drop / failure branches
  (WM-ATOM-07): the check fires exactly when the consumer discards or fails on the input. That is
  an observation of the consumer's behaviour, not an inference about the author's intent, so there
  is nothing for it to be wrong about. A check that cannot be stated that way does not belong at
  `ERROR`.
- **0% false negatives is NOT achievable in the absolute, and a tool claiming it is lying.** A
  false negative is "a real defect the linter did not catch", and the set of all real defects is
  not enumerable — it includes a page that parses perfectly and is simply FALSE. No structural
  linter bounds that.
- **What IS achievable: 0 FN RELATIVE to a labelled corpus.** The fixture corpus IS the definition
  of what the linter promises to catch. `FN = 0` means "every defect we committed to catching is
  caught". That converts an unprovable claim into a regression instrument, and the corpus **GROWS
  every time a real defect escapes in the wild** — so the promise ratchets upward and can never
  silently shrink.

`WM-BENCH-09` **the labelled corpus carries BOTH populations** — `MUST`: the lint corpus holds
`defects/` (one page per check, labelled with the codes it must produce — the FN surface) **and**
`clean/` (conformant pages plus deliberate NEAR-MISSES — the FP surface). The near-misses are the
half that keeps the gate honest, because every one of them is a shape a naive check would flag:
prose documenting the broken forms inside inline code and fences, a quoted comma inside `desc:`, a
trailing comma, the grandfathered legacy-slug `desc:`, a reciprocal link pair, an atom just under
the size budget. A corpus of only defects measures nothing about false positives.

An unlabelled page expects NOTHING, so adding a fixture without declaring it surfaces as a false
positive rather than silently weakening the corpus.

`WM-BENCH-10` **match on the CHECK CODE, never on message text** — `MUST`: every lint finding
carries a stable kebab-case code, tagged at its own check site (`SEV path:line [code] — msg`), and
the benchmark scores the `(file, code)` multiset. Deriving the identity from the message would mean
a finding is re-labelled whenever someone improves its wording — which punishes improving wording
and silently breaks every machine consumer (this benchmark, the heartbeat dedupe, a suppression
file). Line numbers are deliberately NOT part of the match: a line-exact label makes the corpus
painful to extend, and a corpus people avoid extending stops growing, which is the one thing
WM-BENCH-08 depends on.

`WM-BENCH-11` **gate the COVERAGE, not just the score** — `MUST`: the lint gate fails when FP or
FN rises **and** when the number of covered check codes or labelled findings SHRINKS. The cheapest
way to make a failing benchmark green is to delete the label that was failing; without this the
instrument certifies its own erosion. A check that genuinely cannot be exercised in a fixture
(e.g. `link-downward-cross-scope`, whose rule is disabled outside a real scope path by design)
`MUST` be recorded as such in the cases file with where it IS covered — an uncovered check nobody
wrote down is indistinguishable from one nobody noticed.

## WM-BENCH — retrieval is MEASURED, not asserted

`WM-BENCH-01` **frozen-fixture-corpus** — the benchmark runs against a COMMITTED fixture corpus,
never the live one. A live corpus changes weekly, so every run would be incomparable to the last
— the opposite of a regression instrument. Pointing the harness at a live corpus (`--corpus
<path>`) is legitimate for a SPOT CHECK and never for the gate; no separate live-mode flag exists,
and none should be added — a dedicated flag would make the unrepeatable run look like a supported
mode of the instrument rather than an off-label use of it.

`WM-BENCH-02` **queries-written-from-the-SYMPTOM-side** — each case is `(symptom query → expected
element id)`, phrased in the words a future session would actually have. Reporting `hit@1`,
`hit@3`, `hit@10` and MRR.

`WM-BENCH-03` **deterministic-offline-estimator** — the token estimator is stable, hermetic and
monotone in output size, and is documented as a RELATIVE instrument; raw bytes are reported
alongside so every number stays auditable. A bias identical on both sides of a comparison cancels
in the delta.

`WM-BENCH-04` **cost-is-END-TO-END** — `MUST`: the metric is `tokens(search output) + tokens(the
follow-up read it forces)`. A per-call metric flatters a lean listing (tiny output) while hiding
the hop it forces, and equally flatters a fat one-shot that needs none. Only the total answers
the real question — *what does it cost to hold this fact?*

`WM-BENCH-05` **committed-baseline-and-a-regression-gate** — the baseline JSON is committed and
the run FAILS if accuracy drops or token cost rises beyond tolerance, wired into the test suite so
a regression cannot ship quietly.

`WM-BENCH-06` **a-baseline-captured-on-a-broken-fixture-stays-broken** — the fixture is not
"corpus that should be fixed", it IS the baseline. Re-capturing it casually destroys the ability
to compare against every prior version. Re-capture only when the DEFAULT behaviour legitimately
changed, and record the before/after numbers in the commit that does it.

`WM-BENCH-06a` **a-clean-lint-is-a-precondition-of-a-valid-measurement** (issue #119) — `MUST`:
the harness refuses to score a corpus `memgrep lint` reports an `atom-dropped-props` finding for
(`--allow-dropped-keywords` required to override). A comma inside `keywords:` has everything
after the first comma DISCARDED by the parser, so a truncated atom's recall surface makes
`hit@1/3/10` unable to tell "the ranker missed it" from "nothing could ever have retrieved it" —
the loss is silently absorbed into the baseline instead of reported, and a later ranker
improvement earns no credit for a query that was structurally unretrievable. The one documented
exception is WM-BENCH-06's own legacy fixture, which is INTENTIONALLY kept in the broken form and
must pass the flag explicitly; the primary (conformant) corpus must never need it.

`WM-BENCH-07` **measure-the-binary-under-test** — `MUST`: the harness runs the build being
evaluated, not whatever is on `PATH`. Otherwise every measurement silently scores the INSTALLED
build and reports the old numbers as the new build's improvement — a self-confirming result that
looks like a successful experiment.

`WM-BENCH-07a` **the-binary-pin-binds-EVERY-shelling-test, not only the benchmarks** — `MUST`:
any test that invokes the tool as a subprocess pins the build under test exactly as WM-BENCH-07
requires of the harness. A resolution ladder that falls through to `PATH` makes a test's verdict
depend on what happens to be INSTALLED, and the failure is silent in the worst direction: the
test PASSES against a stale build and starts failing the day the machine is repaired, so the
repair looks like the regression. Measured 2026-07-28: nine assertions across two suites still
expected the pre-`WM-RCL-06b` filename locator and had been green only because an older binary
was ahead of the tree build on `PATH`; the four benchmark gates, which DO pin, reported `no
change` throughout — which is exactly how the stale expectations were distinguished from a real
regression.

## WM-AUTH — the authoring contract

`WM-AUTH-01` **route-through-a-verb** — `MUST`: do not hand-author wikimem markdown. Every
write goes through a memgrep write verb (`new-page` / `add-atom` / `add-lesson` / `migrate`),
which synthesise valid syntax by construction. Hand-editing is reserved for an in-place REPAIR
of existing prose, and even then the atom/lesson SYNTAX `MUST` match what the verbs emit.

`WM-AUTH-02` **validate-and-lint-BEFORE-AND-AFTER-every-edit** — `MUST`: every editorial step
BOTH begins and ends with `memgrep validate <page> && memgrep lint <page>`. A non-zero exit
after the edit is a defect to fix NOW, before moving on.

The BEFORE half is not symmetry for its own sake — without it there is no way to tell a defect
you INTRODUCED from one that was already there, so every pre-existing finding gets attributed
to the current edit (or, worse, the current edit's damage hides inside a pile of old findings
and is never noticed). Measured 2026-08-04: a session added 8 `link-one-sided` violations while
repairing the memory system and only caught them because a heartbeat happened to report the
corpus total moving 47 → 55. A per-page before/after delta makes that automatic instead of
lucky.

`WM-AUTH-02a` **check-the-scope-direction-too** — `MUST`: the after-pass includes the
cross-scope link direction (WM-SCOPE). Links run LOCAL → PROJECT → USER and laterally;
a USER page linking DOWN to a PROJECT or LOCAL page (except a PROJECT page published to USER by a symlink in the USER root, owner 2026-12-11) is `link-downward-cross-scope` and is a
defect, because the USER corpus is machine-wide while its target may not exist in the next
project at all — a downward link is a reference the reader can be structurally unable to
resolve.

`WM-AUTH-03` **pick-scope-first** — `MUST`: run the WM-SCOPE-03 write gate BEFORE writing and
route LOCAL / PROJECT / USER accordingly; unsure → LOCAL.

`WM-AUTH-04` **stay-on-topic** — a case page holds CASE facts; a transferable way of WORKING
(how to diagnose/verify/falsify) belongs to the methodology page that owns it (nearly always
USER scope), not scattered into a case page.

## WM-CLI — the memgrep verb surface

`WM-CLI-01` **verbs** — `memgrep` dispatches EXACTLY these verbs (main.rs), these spellings:

<!-- @spec:memgrep-verbs v1 — authoritative; the conformance test extracts the block below verbatim -->
```text
recall
prose
recall-mem-topic
recall-mem-atom
find
overview
atom
atom-page
fact
links
find-claude-mem-ref
find-trdd
new-mem-topic
new-mem-atom
add-lesson
update-mem-topic
update-mem-atom
replace-mem-topic
delete-mem-topic
delete-mem-atom
move-mem-atom
merge-mem-topic
merge-mem-atom
split-mem-topic
split-mem-atom
reference-mem-topic
reference-mem-atom
migrate-mem-atom
lint
validate
index
reindex
```

`WM-CLI-14` **legacy-renames** — `new-page`→`new-mem-topic`, `add-atom`→`new-mem-atom`,
`edit`→`update-mem-topic`, `migrate`→`migrate-mem-atom`. A legacy spelling still dispatches
(`dispatch_key()` in main.rs resolves it onto the replacement BEFORE the match statement runs) and
prints a one-time stderr deprecation notice — stderr, never stdout, because a caller script that
parses stdout (an atom id out of `add-atom`'s output, say) must not have that output corrupted by
the notice. `add-lesson` is NOT one of these: nothing in `dispatch_key()` maps it away, so it
stays a first-class, non-deprecated verb (WM-CLI-16 folds its behaviour into `update-mem-atom
--lesson` as an ALTERNATE invocation, not a replacement — both remain live).
`recall-mem-topic`/`recall-mem-atom` are likewise NOT legacy — they are non-deprecated named
spellings of `recall`'s two hops (WM-CLI-15), never warned about.

`WM-CLI-02` **read-verbs** — `recall` (rank by symptom), `find` (keyword DSL: `+must`,
`-exclude`, `"exact phrase"`, wildcards; `--only-notes` searches the lessons), `fact`, `atom`,
`atom-page`, `links`, `overview`, `find-claude-mem-ref`, `find-trdd`. Reads are free of side
effects.
`recall` and `find` carry the layered-output surface — `--output basic|medium|full` (default
`basic`), `--with-keywords`, `--with-notes`/`--no-notes` — and `recall <ATOM-ID>` is the exact
second hop. See WM-RCL-06/07/08, which own the contract.

`WM-CLI-15` **recall-hop-spellings** — `recall-mem-topic` and `recall-mem-atom` are the SAME code
path as `recall` (one `main.rs` match arm, three patterns), not legacy aliases: they let a caller
SAY which hop it means instead of relying on the shape of the query to imply it.
`recall-mem-topic <QUERY>` is hop 1 (rank PAGES by a symptom phrase); `recall-mem-atom <ID>` is
hop 2 (print ONE atom in full). Both accept every flag `recall` does.

`WM-CLI-02a` **superseded-excluded-by-default** — `recall` and `find` `MUST` omit atoms marked
`status:superseded` from their results unless `--include-superseded` is passed. A superseded atom
is retained deliberately (the correction protocol demotes, never deletes — WM-LES), but it states
something that is NO LONGER TRUE; surfacing it beside live atoms is how a reader acts on a fact
the corpus already retracted. The flag exists for auditing the retraction history itself.

`WM-CLI-03` **write-verbs-synthesise-syntax** — `new-mem-topic` (was `new-page`; valid
frontmatter plus a mandatory Notes section; refuses to overwrite), `new-mem-atom`
(was `add-atom`; `--desc` stored
QUOTED ≤200 chars; id/dates/syntax synthesised so a malformed atom is impossible), `add-lesson`
(anchors `[^N]` from the atom body; DO-NOT/BECAUSE/DO on stdin).

`WM-CLI-17` **trdd-backlink-is-optional-and-warned** (TRDD-YMDE95LT) — an atom `MAY` carry a
`trdd:` block-prop naming the TRDD that produced it, in the canonical `TRDD-XXXXXXXX` spelling.
`new-mem-atom --trdd` and `update-mem-atom --trdd` accept it in any sanctioned spelling
(`TRDD-XXXXXXXX`, `#XXXXXXXX`, bare 8 base36 chars, any case) and `MUST` canonicalise before
storing; an unparseable citation `MUST` be refused rather than stored, because a backlink to a
card that cannot exist sends the reader hunting for a file that was never there. Its ABSENCE
`MUST` warn on stderr and `MUST NOT` fail the write: the corpus predates the field, so a gate
would refuse every write on every page until a mass migration ran, and adoption is designed to
ACCRETE (each new atom carries one; `update-mem-atom --trdd` back-fills an old one).
`update-mem-atom` `MUST` preserve an existing backlink when the flag is omitted, and
`split-mem-atom` `MUST` copy the source atom's backlink onto the new half — both halves came out
of the same decision, and dropping it would un-source half the corpus every time a chore
decomposed an oversized atom. `find-trdd <TRDD-ID> [PATHS]` is the reverse hop (WM-CLI-18).

`WM-CLI-18` **find-trdd** (TRDD-YMDE95LT) — `memgrep find-trdd <TRDD-ID> [PATHS]` lists every atom
whose `trdd:` cites that card, one `<page-rel-path>#<atom-id>\t<stored-citation>` per line, sorted
and deduped. Matching canonicalises BOTH sides, so the spelling the writer happened to use cannot
change the answer. It is a LIVE walk with no index fast path — the query is occasional, and an
`atoms.trdd` column would cost a schema version whose migration clears the file ledger and forces
a full re-parse of every corpus on the machine. Its purpose is the first hop of the
`commit-discipline.md` provenance chain, traversed BACKWARD: given a decision, which facts did it
put into the corpus — so a superseding card can enumerate the atoms still asserting the old
answer instead of recalling by symptom and hoping they surface.

`WM-CLI-11` **write-concurrency-gate** (TRDD-7YHT3FNK) — EVERY write verb `MUST` hold the
scope's write lock for the whole read→modify→write, and `MUST` accept an optional
`--base-sha256 <hex>` compare-and-swap guard. The lock is `flock(EX)` on
`<global-state>/memory-maint-<sha16>.lock`, where `sha16` is the first 16 hex of sha256 over the
REALPATH-resolved scope-root path string — computed identically in Rust and Python so memgrep
and the Python transaction core mutually exclude, and so a symlinked page takes its canonical
scope's lock instead of forking a second one. Acquisition BLOCKS with a bounded timeout
(`MEMGREP_LOCK_TIMEOUT_S`, default 10s): the kernel's flock queue IS the write queue, so
concurrent writers serialise rather than fail. When `--base-sha256` is supplied and the live
page's hash differs at lock-acquisition time, the verb `MUST` write nothing and fail with
EXACTLY: `The content of the wikimem file changed since your command was enqueued. Please reread
the file first.` Verbs invoked WITHOUT the flag are still lost-update-safe, because their read
now happens under the lock. `migrate-mem-atom` locks BOTH scopes, ordered by lock path, so two
migrations in opposite directions cannot deadlock.

The write gate `MUST` also refuse:

- **a frontmatter that is never closed** (GitHub #445): the page opens with `---` and either no
  `---`/`...` line follows, or a line of the block up to the first one is not frontmatter. A
  frontmatter line is blank, indented, a `- ` item, a `# ` comment or a `key:` line at column 0; a
  `##` heading is body. A `---` rule in the body of a sound page is legal.
- **a new or changed description below the lint minimum** (GitHub #446): when the write introduces
  or changes the page `description:`, it is held to the `page-description-too-few-phrases` minimum
  (4, `MEMGREP_LINT_MIN_PAGE_PHRASES`), and it may not be dropped (`page-no-description`). "Changed"
  compares the set of distinct phrases, so re-quoting and removing repeats pass, and an old page
  below the minimum stays editable while its description is not touched. The phrase union of
  `merge-mem-topic` is not a new description. `new-mem-topic` in content mode refuses content
  without a description.

`WM-CLI-12` **update-mem-topic-is-the-replace-primitive** (TRDD-7YHT3FNK) — `memgrep
update-mem-topic --page <PAGE> --old-file <F1> --new-file <F2>` (was `edit`) is the sanctioned
replace-X-with-Y primitive for a live page: raw bytes, plain substring, NEVER a regex. It `MUST`
apply only when the old text matches the page exactly and UNIQUELY. Zero matches, or a
`--base-sha256` mismatch, `MUST` produce the WM-CLI-11 refusal verbatim and write nothing; more
than one match `MUST` be refused naming the count unless `--replace-all` opts in explicitly. It
exists so an agent can edit a page WITHOUT reading the whole page into context — which is why it,
and not raw shell, is the scriptable path. On the harness index `MEMORY.md` the verb `MUST` refuse before reading anything and name the helper
`scripts/memory_md_redirect_cli.py`, which repoints the links of merged-away pages (GitHub #386).

Their flags, which WM-CLI-10 holds them to:

- `new-mem-atom --page <PAGE> --keywords <LIST>` (was `add-atom`) — both MANDATORY, and each for a
  reason the verb exists to enforce. `--page` must ALREADY exist (the verb appends; it never
  creates a page, so a typo cannot silently mint an orphan). `--keywords` is the RECALL SURFACE: a
  comma-separated key-phrase list whose internal spaces become `_`, i.e. the verb applies
  WM-ATOM's phrase grammar for the author. Omitting it is unrepresentable because an atom with no
  keywords is unfindable (WM-RCL-01) — a write that succeeds into invisibility is the worst
  outcome available. Optional: `--desc`, `--type`, `--trdd`, `--hidden`, `--claude-mem-ref <NOTE>` (the harness note the atom mirrors, which `find-claude-mem-ref` looks up) and `--claude-mem-hash <HASH>` (that note at harvest time). The last two take one token: no spaces, commas, quotes or brackets. `update-mem-atom` takes them too and keeps the current value when they are left out; they are not valid with `--lesson`.
- `update-mem-atom --lesson --atom <ID>` (WM-CLI-16) — folds `add-lesson`'s behaviour into
  `update-mem-atom` as an ALTERNATE mode: body-on-stdin becomes the DO-NOT/BECAUSE/DO lesson text,
  `--atom` names the atom it corrects/annotates, and `--supersedes` (bare, no value in this mode)
  / `--retire-atom` take on their `add-lesson` meaning. `--atom` is required with `--lesson` and
  illegal without it (plain atom-authoring mode already has its own target via `--supersedes
  <ID>`, WM-CLI-13). `add-lesson` itself stays live and unchanged — this is a second way to reach
  the same effect, not a deprecation.
- `add-lesson --page <PAGE> --atom <ID> --keywords <LIST>` — three mandatory flags: a lesson is
  recalled by symptom exactly as an atom is, and it MUST name the atom it anchors onto.
- `new-mem-topic --tier <T> --name --description --type` (was `new-page`), plus `--globs` (a
  `hub`'s file ownership, per WM-WIKI) and `--functionality` (the hub's subject). **There is no path flag** —
  the destination is always `<scope root>/<name>.md`, so the FILE name and the `name:` slug are now
  necessarily the same string. That is a deliberate narrowing, not an oversight: the
  two used to be separable, and wikilinks still resolve through `name:`, so keeping them equal by
  construction removes the class of page whose file is named differently from its slug rather than
  leaving `[[link]]` resolution to depend on an author's care. **Content-CREATE mode**
  (TRDD-XI10BA5D A3 step 2): supplying `--content-file <PATH>` or `--content <TEXT>`/`--content -`
  (stdin, the only stdin path) replaces scaffolding entirely — the caller's bytes ARE the complete
  page (frontmatter and `## Notes and lessons learned` included), routed through the ONE shared
  write gate (`write_gated_with`); it still refuses when the page already exists, naming both this
  verb and `replace-mem-topic` as the alternative. Content flags and scaffold flags combined are
  not accepted in the same call.
- `new-mem-topic --scope <local|private-project|public-project|user>` — PUBLICATION reach, and
  deliberately NOT `--type` (that is the CONTENT class `user|feedback|project|reference`, which is
  independent of where a page lives: a PROJECT page may legitimately be `type: reference`).
  `public-project` emits `publish-globally: true` into the frontmatter BEFORE the bytes reach
  `atomic_write_page`, so that call's reconciliation creates the USER-root symlink in the SAME
  write — the field and the link can never be born apart (TRDD-RY0IJBJI). `private-project` emits
  `false`; `local` and `user` emit nothing, the field being a PROJECT-scope concept. Omitted, the
  field is left to reconciliation, which defaults a PROJECT page to `false`.
  **DONE (owner directive 2026-08-27; removed 2026-08-28): the path flag is GONE from this verb.**
  (Written without the literal flag token on purpose: `test_the_spec_names_no_flag_that_does_not_exist`
  scans this span for `--`-prefixed tokens and cannot tell a denial from a promise, and it is right
  not to try — a spec that spells a dead flag invites someone to "restore" it.) A
  path is an internal implementation detail that may change between versions or be relocated by the
  user, so no memgrep verb requires one: the destination is derived from `--scope` (defaulting to
  `local`) against the three scope roots, overridable by `WIKIMEM_LOCAL_SCOPE_PATH` /
  `WIKIMEM_PROJECT_SCOPE_PATH` / `WIKIMEM_USER_SCOPE_PATH` and falling back to today's defaults.
  The removal also deleted the check that REFUSED a PROJECT-scope value whose explicitly-supplied
  path fell outside a PROJECT memory root: a derived path is built FROM the scope root, so it agrees
  by construction
  and the contradiction can no longer be expressed. That is the point of the change — not one
  fewer flag, but one fewer way for a caller to state something impossible.

`WM-CLI-04` **add-lesson-supersedes** — `add-lesson --supersedes --atom <id>` `MUST` embed the
atom's current verbatim body as `SUPERSEDED BODY:` and record `supersedes:<atom>`; the optional
`--retire-atom` sets the atom marker `status: superseded, superseded-by:<lesson-id>`
(idempotent). Default correction is in-place same-id (WM-LES-05), never a duplicate.

`WM-CLI-24` **prose** (TRDD-JHHD3S4Z) — `memgrep prose "<QUERY>" [PATHS]` recalls atoms by
natural-language PROSE: every atom in scope is scored by the Jev decision model (one yes/no
question per atom), and all atoms scoring at/above `--threshold <0.0–1.0>` (default `0.9`) print
as the same triage rows `recall` uses. The threshold is the ONLY relevance gate — none is
prefiltered, and there is NO result cap unless the caller passes `--top N` (the owner directive
behind the verb is that no memory may be missed because of a cap). `status: superseded` atoms are
scored BY DEFAULT (status is history, not relevance); `--no-superseded` excludes them. Output
layers follow `--output <basic|medium|full>` with the same lesson/keyword resolution switches as
`recall`. COST + PRIVACY are part of the contract: every scored atom's full text (desc + keywords +
body + resolved lessons) is SENT to the scoring backend per query — billed per atom, with the
persistent `(query, atom)` score cache making reruns free; `--no-cache` re-scores and writes
nothing. The backend resolves via `$JEV_API`, overridable per call with `--api
<typesafe|openrouter|gateway>` and `--model <MODEL>`; a gateway backend (`$JEV_GATEWAY_URL`)
keeps scored traffic inside the caller's own infrastructure. It is a READ verb: it never mutates
the corpus, never touches the score cache's own files beyond the cache itself.

`WM-CLI-25` **replace-mem-topic** (TRDD-XI10BA5D A3 step 1) — `memgrep replace-mem-topic --page
<PAGE> (--content-file <PATH> | --content <TEXT> | --content -)` replaces a page's COMPLETE
content in one gated write: the caller's bytes ARE the page, frontmatter included — the verb does
NO preservation, NO regeneration, NO `lmd` bump (missing/stale `lmd:` stays a grandfathered lint
finding), exactly one `write_gated_with` call on the whole proposed page. It refuses when the
page does not exist (create through `new-mem-topic`'s content mode instead); `--base-sha256
<HASH>` is the CAS staleness guard (refuses with the WM-CLI-11 message when the page vanished or
changed under the caller). `--retire-atom <ID>` (repeatable) exempts a dissolved atom id from the
id-persistence rule — re-minting it is legal ONCE (a retire-then-re-mint), refusing a second
time via the verb-level within-page duplicate check that runs before the lock. `allow_body_rewrite`
is unconditionally true on this verb: a whole-page rewrite mutates every surviving atom's body by
contract (the same per-call blast radius as `update-mem-topic`'s accepted ceiling). The
one-sided-link removal ceiling applies: dropping the page's half of a reciprocal link pair, or
dissolving an id other pages still `[[link]]`, creates edges no rule polices — `--retire-atom`
declares the intent, the caller owns the holders. The link half of this ceiling is REPLACED by the WM-CLI-29 gate and its --retire-link flag once implemented (TRDD-F8EIVTSG increment 4); until then the ceiling stands.

`WM-CLI-13` **new-mem-atom-supersedes** — `new-mem-atom --supersedes <ID>` (was `add-atom
--supersedes`) `MUST`, in one transaction: mark the target atom `status: superseded,
superseded-by:<new-atom-id>`, move its marker + body verbatim below the page's `## Superseded`
heading (creating it, before `## Notes and lessons learned`, when absent), then insert the new
atom (the caller's body/keywords) at the normal `new-mem-atom` position. Refuses a target that
already carries `status:` (chain by superseding its successor, never re-superseding directly).
This is the WM-LES-09 lesson-free path — `add-lesson --supersedes` (WM-CLI-04) stays the path for
a supersession that records a mistake.

`WM-CLI-26` **update-mem-atom** — `memgrep update-mem-atom --page <PAGE> --atom <ID>` rewrites ONE
atom's body/`desc`/`keywords` in place: the id, `ocd`, and `type` are untouched, and every `[^N]`
reference into the atom stays valid because the marker never moves or renumbers. The new body
reaches the verb ONLY through an explicit channel — `--body <TEXT>`, `--body -` (stdin, the one
stdin path), or `--body-file <PATH>`; `--body` and `--body-file` are mutually exclusive, and a
metadata-only call (no body flag) leaves the body byte-identical even when stdin carries bytes —
never implicitly from stdin (TRDD-XI10BA5D A3, the 2026-09-24 data-loss near-miss where a
placeholder heredoc beside `--desc` silently replaced an atom body; the id-set rule cannot see a
body rewrite because the id survives). A call that would change nothing — no body flag and none
of `--desc`/`--keywords`/`--trdd`/`--status` — is REFUSED with a non-zero exit naming `--body -`/
`--body-file` (janitor#322; it used to print "updated atom" and exit 0 with nothing written). A body channel aimed at an empty-body footnote-lesson
refuses BEFORE reading stdin, so `--body -` cannot hang. `--desc`/`--keywords` are each optional
and, when omitted, the current value is kept unchanged (this is a targeted rewrite, not
`new-mem-atom`'s all-fields-required authoring). `--status valid|superseded` sets the `status:`
prop of the atom or of a lesson addressed by its own `ATOM-…` id (janitor#331); a call with no body
flag and no `--desc`/`--keywords`/`--trdd`/`--status` changes nothing and is refused rather than
reported as an update (janitor#322). `--dry-run` prints the rewritten marker + body
and writes nothing — the preview every mutating verb below also carries, because a corpus-mutating
command that changes structure (not just one field) earns a look-before-you-leap. (Numbered WM-CLI-17 until 2026-10-07; the archived cards 8COB99QQ and ZNCH1MUT cite it under the old number.)

`WM-CLI-27` **delete-mem-topic** — `memgrep delete-mem-topic --page <PAGE> --force` retires a page
to `.trashcan/`; it `MUST NOT` ever unlink the file (RULE 0 — knowledge is relocated, never
destroyed). `--force` is REQUIRED even outside the referrer case: deleting knowledge is not a
routine operation, so the flag alone is the deliberateness gate. When another page's `## See
also`/wikilink refers to the target, the command REFUSES unless `--force` is also overriding that
refusal (the same flag serves both gates — requiring two different flags would let a caller
satisfy one without ever seeing the other's warning). `--dry-run` previews the destination path
and any referrer warnings without writing. (Numbered WM-CLI-18 until 2026-10-07, when the duplicate with find-trdd was resolved; no citation meant this clause.)

`WM-CLI-19` **delete-mem-atom** — `memgrep delete-mem-atom --page <PAGE> --atom <ID>` removes one
atom and renumbers the `[^N]` footnotes that follow it, keeping the corpus's numbering contiguous.
Exactly one of `--with-lessons` (also delete the `[^N]:` definitions the atom references) or
`--keep-lessons` (strip only the now-gone in-body refs, keeping the definitions — for a lesson
SHARED with another atom on the same page) applies when the atom owns lessons; `--dry-run` prints
the plan and mutates nothing.

`WM-CLI-30` **move-mem-atom** (GitHub #358 item 4) — `memgrep move-mem-atom --page <PAGE> --atom
<ID>` moves one atom INSIDE its page: the marker line and the body, byte-identical, go to where
`new-mem-atom` would insert them, above the earliest of the link sections, `## Superseded` and the
Notes heading. It is the repair verb for `atom-after-footer` (WM-LINT-11) and for an atom in a link
section (WM-LINT-12). When the atom stood in a link section, every page link of its body that the
section does not already carry as a bullet `MUST` stay there as a bare `- [[target]]` bullet, placed
with the section's own bullets above its first atom. The id, the props, the `[^N]` citations and
every other atom stay unchanged. `lmd:` is not bumped (WM-NOTE-04: no fact changes). One gated atomic
write under the scope lock (WM-CLI-11). An atom already above the footer is a no-op with exit 0. It
refuses, writing nothing: an unknown id, a lesson id, a `status: superseded` atom, and an atom
followed by `[^N]:` definitions with no heading between. It carries `--dry-run` (prints the resulting
page) and the WM-CLI-11 `--base-sha256` guard. A move to ANOTHER page is `migrate-mem-atom`.

`WM-CLI-20` **merge-mem-topic / merge-mem-atom** — `memgrep merge-mem-topic --from <PAGE> --into
<PAGE>` folds every atom + lesson of `--from` into `--into`, renumbering footnotes to labels free
on the destination, then tombstones the source page (never deletes it — WM-LES-06 applied to a
whole page). `memgrep merge-mem-atom --page <PAGE> --atom <ID> --into <ID>` does the same at atom
granularity:
both atoms live on the SAME page, `--atom` is folded away (marker + body removed after the fold),
`--into` survives and keeps its id/`ocd`/`desc`/`type` while gaining the merged body/keywords.
Both carry `--dry-run` (compute and print the merge without writing) and a `--base-sha256` guard
checked against the destination page's (`--into`) current bytes.

`WM-CLI-21` **split-mem-topic / split-mem-atom** — `memgrep split-mem-topic --page <PAGE> --atoms
<IDS> --into <NEW_PAGE> --name <NAME> --description <DESC>` moves a comma-separated set of atoms
(with their `[^N]` lessons) OFF `--page` onto a brand-new `--into` page (refused if it already
exists — never overwrites), wiring the `## See also` link both ways per THE LINK LAW. `--atoms`
takes any of the three id spellings (WM-CLI-09), comma-separated. `memgrep split-mem-atom --page
<PAGE> --atom <ID> --at <WHERE> --desc <DESC>` instead splits ONE over-long atom in place into two
atoms
on the SAME page: `--at` is either a literal substring found in the atom's body (the second atom
starts at the first body line containing it) or an absolute 1-based file line number; `[^N]`
references divide by which half's prose cites them. `--desc` for the new second atom is required;
`--keywords`/`--type` for the new second atom default to the original atom's own values when
omitted. Both carry `--dry-run`.

`WM-CLI-21a` **topic-split-retunes-both-halves** (TRDD-3AKSYZRV) — a split by TOPIC, unlike a
split by SIZE, leaves the FIRST half holding a recall surface written to serve BOTH subjects, so
`split-mem-atom` `MUST` accept `--orig-keywords` and `--orig-desc` re-tuning the ORIGINAL atom, and
`MUST` hold them to the same floors as the new half's. They are applied to the original marker IN
PLACE and `MUST NOT` rebuild it: a rebuild resets `ocd` to today and drops every prop the builder
does not know (`status:`, `superseded-by:`, `claude_mem_ref:`). The original marker's `lmd` bumps
on every split — its body just lost half its content. Omit both for a size-only decomposition,
where the two halves are still the same subject.

`WM-CLI-21b` **split-reassigns-the-trailing-lesson-anchors** (TRDD-3AKSYZRV) — `add-lesson` appends
its `[^N]` to the END of an atom's LAST body line, so a trailing anchor records nothing about which
sentence it belongs to. On a split, that line becomes the SECOND half's last line, which would hand
EVERY pre-existing lesson to the new atom — including one whose `supersedes:` prop names the id the
FIRST half keeps. So `split-mem-atom` `MUST` move the trailing anchor run to the first half by
default, and `MUST` accept `--lessons-to-new <LABELS>` naming the ones that belong to the new topic.
A ref sitting MID-PROSE `MUST NOT` be moved: an author placed it beside the claim it annotates, so
it travels with that prose. A split whose new half would be left with nothing but anchors `MUST` be
refused.

`WM-CLI-22` **reference-mem-topic / reference-mem-atom** — `memgrep reference-mem-topic --page
<PAGE> --to <PAGE>` wikilinks two pages' `## See also` sections in BOTH directions in one edit —
THE LINK LAW (WM-WIKI), so a caller can never wire only one end. `memgrep reference-mem-atom
--page <PAGE> --atom <ID> --to <PAGE>` instead adds an inline `[[wikilink]]` inside one atom's
body, wiring the reciprocal
link onto the target page's `## See also`. Both carry `--dry-run` (report what would change
without writing) and the WM-CLI-11 `--base-sha256` guard, checked against `--page`'s bytes.

`WM-CLI-23` **verb-free-note-search** (`--find`) — `memgrep --find '<query>' [PATHS]` runs the
`find` verb's keyword DSL (WM-CLI-07: `+must`, `-exclude`, `"exact phrase"`, wildcards) WITHOUT
naming a verb at all, mirroring `--where`'s verb-free boolean-query surface (WM-BASE). It is
intercepted before clap parses argv — the same mechanism `--where` uses — so, like `--where`, it
does not appear as a `Commands:`/`Options:` entry the way a normal flag does; run `memgrep --find`
with no query to see its own usage hint.

`WM-CLI-05` **index-sidecar** — the corpus is indexed into a SQLite sidecar (`.memgrep/`);
`index`/`reindex` build/refresh it; `validate` checks index/page health. Besides the index
status line, `validate` prints one `WARN <page>:<line> [page-duplicated-section]` line per section
repeated verbatim (same heading, same body; janitor#315, the same check as lint rule WMPAGE-012).
It is a WARN and does NOT affect the exit code: the spec defines no duplicated-section floor
(`gate_floor=false`), so it must not newly block a `validate && lint` write loop. Lint owns the
body checks; `validate`'s `page-duplicated-section` WARN is a convenience mirror of lint WMPAGE-012,
and a `NONE` line from `validate` means "no index failure", not "the pages are clean". The file watcher
debounces ~500 ms behind writes — a consumer `MUST NOT` re-query in the same turn it wrote.

`index`/`reindex` share three flags:

- `--full` — ignore the change-detection ledger and rebuild the SQLite index from scratch. It is
  the escape hatch for WM-IDX's freshness model: that model is an OPTIMISATION, so there must be a
  way to distrust it, or a bug in change-detection becomes unrecoverable from the CLI.
- `--markdown` — build the LEGACY markdown doc-generator (`memory-index.md`) instead of the SQLite
  index. Legacy is the operative word: `memory-index.md` is a non-note the walk deliberately
  excludes from ranking (WM-RCL), so this output is for humans, never a retrieval surface.
- `--write` — `--markdown` ONLY: write to `<root>/memory-index.md` instead of stdout. Defaulting to
  stdout is what keeps a doc-generator from silently rewriting a corpus file that a reader merely
  wanted to look at.

`links` carries `--broken` (targets that do not exist), `--orphans` (files with no inbound links),
`--to <NOTE>` (that note's out-links) and `--from <NOTE>` (its backlinks). They are REPORTS, not
lints: a broken link may be a legitimate forward reference — WM-WIKI explicitly permits authoring
`[[name]]` before the page exists — so failing on one would punish the authoring order the model
allows. A link whose target is exactly the word `link` (any case) while no page answers to that name shows
the wikilink syntax in prose: it is not an edge and is never reported broken (GitHub #371).

`fact`/`recall`/`find`/`atom` carry `--full-notes`: keep each lesson's leading `[...]` metadata
prefix, which is STRIPPED by default. The prefix carries the lesson's address (`id`, `status`,
`keywords`, dates — WM-LES), so this is the flag to reach for when the question is *which* lesson
this is or whether it is still `valid`, rather than what it says.

`WM-CLI-06` **token-lean-output** — reads return greppable, capped output; consumers read the top
1–3 hits, not the whole corpus. The exact shape is WM-RCL-06's layer table (the lean triage row by
default), and the cost model is WM-BENCH-04.

`WM-CLI-08` **write-verb-placement-and-uniqueness** — the rules that make a synthesised write
land correctly:

- a `new-mem-atom` block is inserted immediately BEFORE the earliest footer heading (WM-NOTE-08), else at
  EOF (WM-NOTE-07 narrows it further). Not cosmetic: the atom parser terminates a body at the next heading,
  so appending at EOF past that heading would put the new atom's body inside the lessons section
  and truncate it to nothing;
- atom-id uniqueness is checked across the WHOLE OWNING SCOPE, not just the target page, because
  recall walks the scope and WM-ATOM-06 requires corpus-unique ids;
- a new footnote label is allocated as `max(existing numeric labels) + 1` over BOTH the parsed
  tree AND a raw scan — see WM-ATOM-08 for why the parsed maximum alone is a collision;
- `new-mem-topic` REFUSES an unknown `--tier`, an empty `--name`/`--description`/`--type` after
  trim, or an existing destination; it creates parent directories.

`WM-CLI-09` **atom-ids-are-accepted-in-three-spellings, and ambiguity is REPORTED** — `atom` /
`atom-page` accept `^marker`, the canonical `ATOM-XXXX-XXXX`, or the bare 8-char payload,
case-insensitively. When an id matches MORE than one atom the tool prints EVERY `path#id` match
and exits non-zero. Returning an arbitrary one of them would be the worst option available: the
caller cannot tell a unique hit from a coin flip.

`WM-CLI-10` **write-then-reindex-is-synchronous** — every write verb writes via tmp-file + atomic
rename and then reindexes the OWNING SCOPE immediately, in-process. The freshness check
(WM-IDX-02) is what makes correctness independent of this; the synchronous reindex is the
LATENCY half (WM-IDX-08), and it is a different mechanism from an external file watcher.

`WM-CLI-07` **find-DSL** — `memgrep find` takes a keyword DSL (`+must`, `-exclude`, `"exact
phrase"`, wildcards), `--only-notes` to search the LESSONS, `--use-index` for the SQLite sidecar,
and `--top N`. The DSL grammar lives in the Rust crate and is the search surface both the wiki and
the private user-mem search build on.

`WM-CLI-28` **link-mem-topics-and-unlink-mem-topics** — `MUST` (TRDD-F8EIVTSG D6; not built yet, so its new flags are written unquoted until they exist): `memgrep
link-mem-topics --page <PAGE> --to <PAGE> --rel see-also|applies-to` wires BOTH ends, typed, in one
gated edit; --rel is required. `see-also` writes `- [[to]]` under `## See also` on each page;
`applies-to` writes `- [[to]]` under `## Applies to` on `--page`, the radiating side, and
`- [[page]]` under `## Governed by` on `--to` (WM-WIKI-07). A missing section is created at the
layout boundary (WM-NOTE-07) by the single parser (WM-NOTE-10), and the verb is idempotent on an
existing typed edge — never on a `[[x]]` found elsewhere on the page, which is the silent no-op of
`reference-mem-topic` today (WM-NOTE-09). `memgrep unlink-mem-topics --page <PAGE> --to <PAGE> --rel
see-also|applies-to` retires BOTH ends of one typed edge in one gated edit and never removes a
section heading (an empty section is legal, WM-NOTE-10). Both carry `--dry-run` and the WM-CLI-11
`--base-sha256` guard. `reference-mem-topic` becomes an alias of `link-mem-topics` with --rel see-also
(WM-CLI-22), and the WM-CLI-01 verb block gains the two verbs in the SAME change that implements
them, so the block and the dispatcher never disagree. Not yet implemented: TRDD-F8EIVTSG
increment 4; until then memgrep does not conform.

`WM-CLI-29` **link-section-edge-gate** — `MUST` (TRDD-F8EIVTSG D7): the write gate of every write
verb (WM-CLI-11; pre_write.rs) refuses an edit that INTRODUCES any of: the removal of a link-section
heading (WM-NOTE-10), a dropped section edge, foreign content in a link section (WM-LINT-12), or the removal of any other link-section line that the same write does not relocate elsewhere on the page, unless that line is named by --retire-text LINE (repeatable, accepted by every write verb, and echoed in the verb's output so the removal is recorded; TRDD-QAF3N673).
"Introduced" is a before-versus-after comparison of the proposed page bytes, so a pre-existing
defect passes (WM-LINT-04). Per verb:

- `update-mem-topic`, `new-mem-topic` (content mode) and `new-mem-atom`: refuse, with no exception.
- `replace-mem-topic`: the same, unless the dropped edge is named by --retire-link `<TARGET>`
  (repeatable, like `--retire-atom`); --retire-link also retires the far end of that edge, on the
  other page, in the same batch.
- `merge-mem-topic`: the typed edges of the source move to the destination, deduplicated, and each
  far end is re-pointed from the source to the destination in the same batch; the gate accepts a
  removed source edge only when the same typed edge appears on the destination in that batch. Test:
  merge a page that carries all three link sections; every far end ends reciprocal with the
  destination.
- `split-mem-topic`: the link-section edges stay on the source page; only atoms move; the new
  See-also pair is added both ways, as today.

Today none of this exists: the gate refuses only an INTRODUCED one-sided edge
(pre_write.rs:390, `refuse_introduced_one_sided_links`) and WM-CLI-25 records a dropped link as
unpoliced; `merge-mem-topic` re-points nothing (mem_merge.rs:336-349). An out-of-band edit with a raw
editor bypasses the gate; the post-edit lint hook (WM-WIKI-07, WM-LINT-12) is the defence there. Not
yet implemented: TRDD-F8EIVTSG increment 4; until then memgrep does not conform.

## WM-BASE — the base markdown-AST grep mode

`WM-BASE-01` **the-default-mode-is-a-grep** — with NO subcommand, `memgrep` is a
markdown-AST-aware `grep`: `memgrep [OPTIONS] [PATTERN] [PATHS]...`. This is the tool's ORIGINAL
purpose and its default behaviour; the memory verbs (WM-CLI) are a layer ON TOP of it, not a
replacement for it.

This clause exists because the mode was **entirely absent from this spec** while being fully
implemented — and WM-META's authority rule says unspecced behaviour is presumed an error to be
fixed. A large, working, load-bearing CLI surface was therefore one cleanup pass away from
deletion. **A spec that covers only the newest layer is not a partial spec; it is an active
hazard.** Whenever a tool grows a subsystem, the older one needs a clause more urgently than the
new one, precisely because nobody is thinking about it.

`WM-BASE-02` **grep-compatible-core** — the familiar switches keep their `grep` meanings:
`-e/--regexp` (explicit pattern — needed to search for a word that is also a subcommand name),
`-i` (ignore case), `-w` (whole word), `-l` (paths only), `-c` (count per file), plus `--json`
(one object per match) and `--hidden`. A user who knows `grep` must not have to learn a dialect
for the parts `grep` already defines.

`WM-BASE-03` **structure-is-a-first-class-filter** — the pattern is OPTIONAL, because a query may
be purely structural (`--heading` alone is a valid search). The AST filters:

| group | flags |
|---|---|
| code | `--no-code`, `--code`, `--code-lang <langs>` (implies `--code`) |
| sections | `--in <heading-regex>` (that section INCLUDING sub-sections), `--heading`, `--level <n\|2..3\|>=2>`, `--num <1.2\|1.2.*\|>=1.2,<3.5>`, `--depth <n>` |
| frontmatter | `--fm KEY=REGEX` (repeatable, AND) |
| inline emphasis | `--bold`, `--italic`, `--code-span`, `--strike` (each takes the REGEX to match inside that span type) |
| bracketed spans | `--class` (OR), `--class-all` (AND), `--span-class` |
| lists | `--list`, `--no-list` |
| GFM nodes | `--node`/`--no-node` over `table,quote,math,url,image,html,svg,footnote`, plus one sugar flag per kind |

`WM-BASE-04` **`--where` is the composable form and SUPERSEDES the flags** — a boolean DSL
(`path`, `name`, `fm.KEY`, `links-to`/`linked-from` semijoins, with `and`/`or`/`not` and
grouping) e.g. `--where '(path "**/memory/*.md" or path "**/archive/*.md") and not code and
fm.column "dev"'`. `MUST NOT` be combined with the individual filter flags: the flags are an
implicit AND-chain and mixing the two makes precedence ambiguous, so the tool rejects the
combination rather than guessing.

`WM-BASE-05` **a-pipe-must-not-panic** — the binary resets `SIGPIPE` to its default disposition
at startup so `memgrep … | head` exits quietly instead of dying on `EPIPE`. Below the usual
abstraction level of this spec, and stated anyway: it is invisible until a shell pipeline breaks,
and then it looks like a crash in the tool rather than a missing two-line startup call.

## WM-FACT — the one-fact-per-line format

`WM-FACT-01` **a-second-memory-shape** — `memgrep fact` queries a representation DISTINCT from the
page/atom/lesson model the rest of this spec describes: an append-only log of one fact per LINE.
It is not a degraded page and pages are not a degraded log; the two coexist and no rule from one
governs the other.

`WM-FACT-02` **the-line-grammar** —

<!-- @spec:fact-grammar v1 — authoritative -->
```text
<ISO-timestamp> <tag> <tag> … :: <fact text>
```

The separator is a space-padded ` :: `. Tags are whitespace-separated tokens in the middle field:
`#<category>` · `@<component>` · `sess:<id>` · `kind:<k>`. A line lacking the timestamp or the
`::` separator is not a fact and is skipped.

`WM-FACT-03` **the-query-surface** — `--cat` (repeatable / comma list, OR over `#<cat>`),
`--comp` (OR over `@<comp>`), `--session` (`sess:<id>`), `--kind` (`kind:<k>`), `--since`/`--until`
(compared LEXICOGRAPHICALLY against the leading ISO timestamp, which is exactly why the timestamp
leads the line), and an optional positional regex matched against the fact TEXT only — never
against the tags, so a category name in the prose cannot masquerade as a tag.

`WM-FACT-04` **notes-are-OFF-here** — `--with-notes` defaults to OFF for `fact` (unlike its
historical default elsewhere), because a fact line is already the atomic unit: appending a whole
file's lessons to each matched LINE would return the same block once per hit.

## WM-LINT — the lint contract

`WM-LINT-01` **deterministic-fp-free** — `MUST`: `memgrep lint` is deterministic and
false-positive-free; every check it fires is a real defect an author must fix. Example prose
inside backtick inline spans or fenced code is masked (a `[^N]` token in inline code is not a
footnote).

`WM-LINT-08` **every-finding-carries-a-stable-CODE** — `MUST`: the printed line is
`SEV path:line [code] — message`, where `code` is a kebab-case identity for the CHECK, tagged at
that check's own push site. Severity stays the leading token, so `| grep '^ERROR'` is unaffected,
and `[atom-no-keywords]` is greppable on its own. The code — not the prose — is what every machine
consumer keys on (WM-BENCH-10). A parser reading this format `MUST` treat the `[code]` as OPTIONAL,
so output from a binary predating codes still parses: a strict parser would report ZERO findings
against an older binary, which is the worst available way to be wrong about a lint.

`WM-LINT-09` **fixing-is-the-default-and-looking-is-opt-out** — `MUST`: `memgrep lint` autofixes
`publish-globally`/symlink drift on every page it visits, before reporting (owner directive,
TRDD-RY0IJBJI: "autofix this always, no exceptions"). Lint is the only verb that visits pages
nobody is writing, so it is where "always" has to live — reconciliation reachable only from the
write path leaves an unwritten page one-sided forever, maintained by traffic rather than enforced.

Content fixers (the registered safe fixes of rules such as `page-no-notes-section`) never run by
default: only `--apply-fixes` runs them, and the `publish-globally` normalization above stays
unconditional (TRDD-RY0IJBJI).

The reason is DATA INTEGRITY, not tidiness (owner ruling 2026-08-29): executing a memgrep
command or edit against a malformed page **corrupts it and loses data**, so fixing both BEFORE and
AFTER a wikimem page edit is `MUST`, no exceptions. Autofix on a frequent cadence is therefore a
PRECONDITION for every writer that follows — it is what shrinks the window in which an editor can
meet a malformed page — and any proposal to reduce how often it runs is a proposal to widen that
window.

`--no-fix` makes a run REPORT-ONLY: identical findings, zero writes, including the USER
symlink-root reconciliation. It is for **debug and diagnostic use only** (`MUST NOT` be the
default, and `MUST NOT` be used on any path that precedes or follows a write). Answering "what is
currently broken, without changing anything" is a legitimate question — measuring the finding
mix, reproducing a report, checking a hypothesis — and that is its whole remit.

It is `MUST NOT` a way to make a scheduled caller quieter. `wikimem-syntax` is the cautionary
case: it was switched to `--no-fix` on 2026-08-29 to stop it writing on the heartbeat, and
reverted the same day. TRDD-VJL1YTCG Part C — "all the migrations and corrections of errors
reported by the memgrep linter must be carried in background invisibly by the wikimem librarians
agents, not by the main agent" — constrains who SEES maintenance, not whether it happens.
Suppressing the write satisfied neither half; the visibility half belongs in the heartbeat's quiet
filter, and the fixing keeps running underneath.

A consumer that asked for `--no-fix` and got an error `MUST NOT` silently retry without it, and
`MUST NOT` report "no findings": the first restores the write it declined, the second makes a
stale binary indistinguishable from a clean corpus. Fail loudly instead (`MemgrepTooOld`) — the
Python side ships ahead of a hand-`cargo install`ed binary routinely, so this skew is expected,
not exceptional.

`WM-LINT-06` **severity-model** — `MUST`: every finding carries a severity, printed as the LEADING
token (`ERROR` / `WARN` / `INFO`) so `| grep '^ERROR'` is exact. `--min-severity` (default `error`)
gates the EXIT CODE only — every finding `MUST` still print regardless. A model that hid findings
would trade one unusable report (all-noise) for another (silently incomplete).

| severity | meaning | checks |
|---|---|---|
| `ERROR` | corruption or invisibility — it does not parse, resolve, or rank | dangling `[^N]` reference · unquoted `desc:` (atom or lesson) · body-less lesson · supersession without `SUPERSEDED BODY:` · missing `ocd`/`lmd`/`description` · missing Notes section · downward cross-scope link · non-ASCII `⟦` atom marker · unclosed atom props · atom without `keywords:` · dropped props segment · duplicate atom id · `⟦` lesson metadata |
| `WARN` | real, but nothing is lost and the fix is not mechanical | one-sided link (WM-WIKI-04a) · missing or non-ISO atom `ocd`/`lmd` · lesson without metadata / without `id:` / without `keywords:` · superseded lesson with no forward pointer |
| `INFO` | the model BLESSES this shape, or a chore owns it; a pointer, not a defect | uncited page-level lesson · oversized atom (WM-LINT-03) |

The split is measured, not stylistic. Over the three live scopes (164 notes) the corpus held 262
findings of which **150 (57%) were the single INFO check** — an uncited `[^N]:`, which the model
explicitly permits because the Notes section is mandatory even when empty, so a page-level lesson
has no inline referrer BY DESIGN. Rated as errors, the gate failed on every corpus, and a gate that
always fails is one people route around; the genuine errors were unreadable underneath it. After
the split the USER scope reports 161 findings and **8 ERRORs** — a list an author can actually act
on.

A one-sided link is a `WARN` for a reason that outlives this corpus: it cannot be fixed from the
page being edited, because the missing half lives in the OTHER file. Blocking a write on it gates
an unrelated edit behind work its author is not positioned to do.

An oversized atom sat in that same `WARN` row until janitor#200 demoted it to `INFO`: a semantic
decomposition is not mechanical, and at the time no chore could act on it, so calling it a defect
asserted actionable work nothing could dispatch. It stays `INFO` now for the opposite reason —
the `split` chore DOES own it (WM-SCHED-06), so the finding is a queue entry rather than a demand
on whoever happened to touch the page. Both readings agree on the severity; only the argument for
it changed.

`WM-LINT-10` **selection-config-and-output-flags** (TRDD-3HLI7DMK) — `MUST`: `memgrep lint` accepts
the ten flags below and behaves exactly as stated.

- **Label.** A finding whose code is registered prints ` (FAMILY-NNN)` — or ` (FAMILY-NNN · safe-fix)`
  when the registered fixer would clear every finding of that rule on that page (never for a finding the per-page lint does not itself produce, such as `unused-noqa`) — AFTER the message and BEFORE the
  trailing `⟦anchor:…⟧`. `safe-fix` `MUST NOT` be printed when the fixer leaves a finding of that rule on the page. The label says what the fixer can do, not that the change will be written: under `--apply-fixes` the write gate `MAY` still refuse the page, which then stays unchanged and is recorded in the unfixed ledger. A
  finding outside the registry prints no label. The `SEV path:line [name] — msg` prefix is unchanged.
- **Selection.** A selector is `ALL`, a full code (`WMPAGE-010`), a family (`WMPAGE`), any code
  prefix (`WM`) or a kebab name (`page-no-notes-section`). `--select a,b` replaces the config
  file's `select` (default `ALL`); `--extend-select` appends to it. Currently `--ignore` on the
  command line REPLACES the config file's `ignore` list rather than adding to it (not yet decided,
  TRDD-57KAZJI7). A rule is enabled when selected (or extended) and not ignored. A selector given
  on the command line that is not `ALL` and matches no registered rule `MUST` stop the run: the
  error names it on stderr, no finding prints, exit 2. An empty selector, which a trailing comma produces, is an unknown selector. Anything unknown in a lint config, key or
  selector (`select`, `extend-select`, `ignore`, `fixable`, `unfixable`, and the selector lists of `per-file-ignores`),
  invalidates the whole file: see the config bullet below.
- **`--statistics`** replaces the individual finding lines with one line per rule, most frequent
  first: `count<TAB>CODE<TAB>[*]<TAB>name` (`[*]` when a safe fix applies, else empty). The exit
  code is still gated by `--min-severity`.
- **`--exit-zero`** makes the exit code 0 even when findings or a config error would gate the run.
  Findings and the stderr summary still print, and the summary does not claim a clean run.
- **`--output-format`** is `text` (default) or `json`. `json` prints ONE array on stdout, `[]` when
  clean: objects with `severity`, `path`, `line`, `code`, `name`, `message`, `anchor`, `fixable`;
  with `--statistics`, objects with `count`, `code`, `name`, `fixable`. The summary and every
  diagnostic go to stderr only, so stdout stays one valid JSON document.
- **`--config`** names the `.janitor.toml` to use. It `MUST` be readable and valid (an unknown key
  or unknown selector is invalid): otherwise stderr carries `memgrep lint: cannot use --config
  <path>: <cause>`, no finding prints, nothing is linted or fixed, exit 2.
- **`--isolated`** ignores every `.janitor.toml` (built-in defaults plus the command-line flags);
  combined with `--config` it is a usage error, exit 2.
- **`--apply-fixes`** runs the registered content fixers on every page the run visits, before the
  normalization and the report. Per page, under the scope write lock: it plans the fixes of the
  enabled, fixable rules (a rule with a suppressed finding on that page is skipped), and writes the
  result through the write gate. A plan the gate or the fixers refuse leaves the page byte-identical
  and is recorded once, as `<canonical page path><TAB><reason>`, in the unfixed ledger next to the
  scope lock file in the state directory (`<lock name>.unfixed.tsv`); a repeat run adds no second
  line, however the page was named. A refused plan is recorded in the ledger and `MUST NOT` change the exit code, which the remaining
  findings dictate; a write that fails, or that the gate refuses when it re-checks at write time, aborts the run with exit 2. When the discovered config is invalid the fix pass is skipped for both `--apply-fixes` and `--diff` (stderr says so)
  and the run is plain lint. `--apply-fixes` with `--no-fix` or with `--diff` is a usage error,
  exit 2. The ledger is written only under `--apply-fixes`.
- **`--diff`** prints to stderr the change `--apply-fixes` would make and writes nothing: no
  normalization, no fix, no ledger. Per page, a `--- <path>` line then the differing lines as `-`
  and `+` lines, or `refused <path>: <reason>` for a refused plan; a page with nothing to change
  prints nothing. It previews the content fixers only, not the `publish-globally` normalization
  (that has only a writing form). The findings report on stdout is the `--no-fix` report.
- **Discovery and suppression are ON by default.** Without `--config` or `--isolated` a
  `.janitor.toml` is discovered (`[lint]` keys `select`, `extend-select`, `ignore`, `fixable`,
  `unfixable`, `unsafe-fixes`, `per-file-ignores`). Currently discovery starts from the first
  linted path and takes the nearest file at or above it, and a glob in `per-file-ignores` is
  matched against the page path as given on the command line (both not yet decided,
  TRDD-57KAZJI7). Anything unknown in a lint config, key or selector, invalidates the file. A
  DISCOVERED invalid file `MUST NOT` crash or silently stop linting: stderr carries `memgrep lint:
  CONFIG-001 invalid lint config <path>: <cause> (built-in defaults used)` naming the file and the
  cause (the unknown selector, when that is it), the built-in defaults apply to the whole run (none
  of the file's other settings do), the run gates like an ERROR (exit 1) and the stderr summary
  ends with `; lint config error (CONFIG-001)`. CONFIG-001 is not a registered rule and never
  appears on stdout. A finding is suppressed by an inline `<!-- noqa: CODE -->` comment on its
  line, a page-level `<!-- memgrep: noqa: CODE -->` comment, or a frontmatter `lint-ignore: [CODE]`
  list. Currently suppression comments are honoured by the lint command only, not by the write
  gate (not yet decided, TRDD-KTD3N7H6).
- **Suppression findings.** `unused-noqa` (`WMSUP-001`, `WARN`): a named suppression that matches no
  finding. `blanket-noqa` (`WMSUP-002`, `WARN`): a bare `<!-- noqa -->`, which is reported and
  never honored. Both are ordinary selectable rules.
- **Exit codes.** 0: nothing at or above `--min-severity` (or `--exit-zero`). 1: a finding at or
  above `--min-severity`, or a config error from a discovered file. 2: usage error (unknown
  command-line selector, unusable `--config`, `--config` with `--isolated`, any other
  argument error).

`WM-LINT-02` **the-checks** — `lint` fires on, at minimum: `unquoted-desc` (WM-ATOM-03),
`empty-lesson-body` (WM-LES-04), `oversized-atom` (WM-ATOM-01), `superseded-without-body`
(WM-LES-07), `atom-dropped-props` (WM-ATOM-07), a dangling / unreferenced footnote, a one-sided
same-scope `[[link]]` (WM-WIKI-04 / WM-WIKI-04a), the required frontmatter fields (`ocd`/`lmd`/
`description`, legacy aliases `created`/`updated`/`summary` accepted) plus the mandatory
`## Notes and lessons learned` section, a **downward cross-scope link** (WM-LINT-05), and the
INVISIBILITY class — an atom marker opened with a non-ASCII bracket (`⟦`/`【`/`〔`/`「`, the shape
a marker acquires when it is pasted back from recall's DISPLAY output), an atom whose props `[`
never closes, an atom with no `keywords:` (WM-ATOM-04 — no recall surface means no memory), a
lesson whose metadata head uses `⟦…⟧`, a lesson with no `id:` / no `keywords:` / no metadata at
all, a `status:superseded` lesson with no `superseded-by:` pointer, a non-ISO `ocd`/`lmd`, and a
**duplicate atom id**.

`WM-LINT-07` **one-linter-one-grammar** — `MUST`: every check lives in `memgrep lint` and nowhere
else. `scripts/wikimem_syntax_lint.py` is a THIN WRAPPER that picks the default roots, shells out,
and parses the output; the heartbeat detector calls that wrapper. Two implementations of one
grammar drift, and these two did: each side grew checks the other never had, so which defects an
author saw depended on which tool happened to run. A wrapper that cannot resolve the binary
`MUST` exit non-zero — a gate that passes because the checker did not run is worse than no gate.

Three properties this contract requires of the implementation, each of which was a live bug:

- **Lessons are scanned from the RAW definitions**, not from the parsed footnote list: the markdown
  parser only materializes a footnote node for a BALANCED ref+def pair, so linting the parsed list
  silently skipped every UNCITED page-level lesson — which the model makes the NORMAL case.
- **Atom-marker SHAPE checks read the raw line.** An atom the props parser cannot see is exactly
  what a parser-driven scan can never report; fenced and inline code are masked so prose that
  DOCUMENTS the broken form is not a finding.
- **File identity is the canonical path.** One file reachable by two paths (a `publish-globally`
  symlink, a symlinked root) is linted ONCE, or the corpus-unique check reports every atom as a
  duplicate of itself. A byte COPY is not the same file and its ids genuinely do collide.

`WM-LINT-05` **downward-cross-scope-link** — a link from a page in one scope DOWN to a page in a
lower one (LOCAL < PROJECT < USER) is a violation, and the message names WHICH of the two reasons
applies, because they call for different repairs:

| target | reason | the fix |
|---|---|---|
| → LOCAL (from PROJECT or USER) | **PRIVACY** — a page NAME and topic are disclosure even when the body is not, and PROJECT memory is PUSHED | relocate the fact, or genericise the reference; the LINK stays forbidden, but a USER page may name a private note in plain text (no link) unless that discloses undisclosed project or machine information (owner 2026-12-11) |
| USER → PROJECT | **PORTABILITY** — USER memory is inherited by every project, but a project can be deleted, moved or renamed. EXCEPTION (owner 2026-12-11): a PROJECT page published to USER scope by a symlink directly in the USER root is linkable from USER; lint, the write gate and the pair guard of `reference-mem-topic` and `reference-mem-atom` share one predicate, in both orders of the pair (GitHub #436). It covers links only: `split-mem-topic`, `merge-mem-topic` and `migrate-mem-atom --leave-link` move text, so they refuse such a pair in both orders | move the project-specific fact down into PROJECT scope, or publish the page |

Scope is derived from the PATH. The one subtle discriminator is that `.claude/projects/`
(**plural**) is the machine-private LOCAL root while `.claude/project/` (**singular**) is the
git-tracked PROJECT root — one character apart, opposite meanings for privacy. A path matching no
known root yields NO scope and DISABLES the rule for that edge: a wrong guess would either invent
a violation or hide a real leak, and neither is acceptable in a check whose whole job is
preventing disclosure.

`WM-LINT-03` **oversized-budget** — the `oversized-atom` budget is corpus-tuned (default 1500
chars, env `MEMGREP_ATOM_MAX_CHARS`, `0` disables) — set from the live atom-size distribution to
flag only the genuinely-bloated tail, not the healthy median.

`WM-LINT-03a` **budget-warns-never-refuses** — `MUST NOT` refuse a write for being over the
WM-LINT-03 budget. `add-atom` and `add-lesson` emit a warning to stderr and write the body
anyway; the same `atom_max_chars()` the lint reads is the ONE budget, so warning and lint cannot
drift. The over-budget atom is then QUEUED, not lost: WM-SCHED-03's split precheck reads this
crate's own `atom-oversized` findings and the `janitor-memory-split` chore decomposes one per
pass (WM-SCHED-06). Two constraints on any future change here, both learned rather than assumed
— (a) a refusal `MUST NOT` be reinstated while a chore drains the queue, because it charges the
author at the moment they hold the fact and the observed result is an unwritten fact rather than
a smaller one; (b) if the chore is ever removed, the refusal `MUST` come back in the SAME change
— detection without an owner was measured four times over three weeks (TRDD-WN7M829Y) and the
count only ever refilled.

`WM-LINT-04` **the-commit-gate-is-a-delta** — the transaction commit gate (WM-TXN-04) blocks
only lint violations an edit INTRODUCES (before(live) vs after(staged) counts), never a page's
pre-existing violation — the corpus carries legacy defects, so an absolute "block on any lint
hit" would reject every unrelated edit.

`WM-LINT-11` **atom-after-footer** — `MUST`: this clause records what memgrep implements today
(WM-META-05). `memgrep lint` raises `WMATOM-009` (`atom-after-footer`; WARN, no fixer, `gate_floor`
false) for an atom whose marker line is at or after the start of the TRAILING footer region of the
page (WM-NOTE-08, copy 2; memory.rs:8088, 8218-8247). The message reads, verbatim: "atom `^<id>`
sits AT OR AFTER the page's trailing footer region (starts line N) — a link-section lookup like
`--in "Governed by"` misreads it as part of that section; move it back above the footer". A page
whose last heading is not a footer heading has no trailing region, so nothing on it is flagged; an
atom between `## See also` and `## Superseded` is not flagged either, because `## Superseded` is
not a footer heading and the trailing run is then the Notes heading alone. The Python repair gate
`repair_defect` recomputes the same verdict with its own boundary copy
(memory_content_precheck.py:877-886). The message names no remedy beyond "move it back above the
footer", and the repair skill (skills/janitor-memory-repair) never mentions the rule.

`WM-LINT-12` **foreign-content-in-a-link-section** — `MUST` (TRDD-F8EIVTSG D5, revised by TRDD-QAF3N673): `memgrep lint` reports, as WARN, every line of a link section that the WM-NOTE-10 grammar makes foreign, except an atom marker that the atom-after-footer rule (WM-LINT-11) already reports, so one defect gives one finding. A page that is a symlink is skipped: its file belongs to another scope and is linted there. The SAFE fixer (`lint --apply-fixes`, no `lmd` bump, WM-NOTE-04, WM-LINT-09) handles only the shapes it can fix without changing what any atom says. It keeps the section's EDGE SET unchanged, so typed reciprocity (WM-WIKI-07) reports nothing new, and every line it removes reappears on the same page, except an exact frontmatter duplicate:

- an unbulleted line that holds a raw `[[target]]` becomes a bullet in place; the non-blank lines after it that hold no raw `[[target]]` and are neither bullets nor headings are its continuation, and are indented under it;
- a `[^N]:` footnote definition moves to the Notes pool (WM-NOTE-06);
- a known bootstrap placeholder bullet becomes `- (none yet)`;
- a bullet that is only a path equal to an entry of the page's own `globs:` frontmatter is deleted, because the frontmatter holds it.

Every other foreign shape is REPORT ONLY: a HIDDEN LINK, an atom marker block, a prose paragraph, any other placeholder text, and a file, glob, `TRDD-<id8>` or other link-less bullet. Moving such text above the layout boundary would add it to the body of the last atom, because an atom runs from its marker to the next heading (memory.rs `resolve_atoms_from_text`), and that is a content change no SAFE fixer may make. Each message names its remedy, and no remedy is a deletion:

- HIDDEN LINK: remove the code span in place, keeping the annotation, then add the reciprocal typed link on the target. For a `## See also` edge that is `reference-mem-topic`, which finds the forward link already on the page and writes only the back link; for an `## Applies to` edge it is a `## Governed by` entry on the target, and for a `## Governed by` edge an `## Applies to` entry.
- atom marker block: the WM-LINT-11 remedy below.
- prose, a placeholder or a link-less bullet: move it, through a write verb, into the atom or the lesson it belongs to.

The atom-after-footer message (WM-LINT-11) `MUST` also state the exact remedy: move the atom block,
marker line and body, above line N, the earliest footer heading, keeping every `[[link]]` it sat
among as a bare bullet. The Python repair gate `MUST` take its atom-after-footer verdict from
`memgrep lint --no-fix --output-format json` (there is no `--json` flag, and plain `lint` autofixes and so writes the store) instead of recomputing it, so that gate and arbiter have one owner (janitor#227
and janitor#260 were the two disagreeing), and the repair skill and the chore routing `MUST` name the
rule and the remedy. The issue code of the new rule is registered in
design/specs/issue-codes.toml by the increment that implements it, not before. Not yet implemented:
TRDD-F8EIVTSG increment 3; until then memgrep does not conform.

`WM-LINT-13` **no-cheap-silencer** — `MUST` (TRDD-F8EIVTSG D8): for every structural rule — one whose
finding disappears when the structure it inspects is removed — the cheapest edit that silences it
`MUST` either raise another finding or be refused by the write gate; deleting the evidence is never a
free fix. Issue 358 is the counter-example: removing the three link-section headings of a page
cleared every link-section lookup and every link finding that hung on them, and nothing flagged the
loss. Acceptance test, which a conformance test `MUST` hold: on a fixture of a `hub` page that has
`## Applies to`, `## Governed by` and `## See also` sections, each far end reciprocating, apply the
issue 358 edit — delete the three headings and keep the bullets. (a) Through the memgrep write verbs
(`update-mem-topic`, `replace-mem-topic`, `new-mem-atom`) the gate refuses the edit and names the
dropped headings (WM-CLI-29). (b) Written out of band, `memgrep lint` reports strictly MORE findings
than before the edit: at least one typed one-sided link per far end (WM-WIKI-07).

Content that carries no edge and no heading, the link-less foreign shapes of WM-LINT-12, has no structural witness: once it is deleted out of band, no stateless lint can tell that it existed. For such content this clause binds through the write gate alone: a write verb that removes link-section text `MUST` relocate it in the same write or name it for retirement (WM-CLI-29), and an out-of-band deletion of link-less text is a known limit that no lint reports. Edge- and heading-bearing structure keeps both halves above. Narrowed in 4.0.0 (TRDD-QAF3N673).

Today neither half holds: the section-blind lint reports nothing new (WM-NOTE-09). Not yet
implemented: TRDD-F8EIVTSG increment 4; until then memgrep does not conform.

## WM-MIG — the migrate contract

`WM-MIG-01` **move-atom-plus-baggage** — `memgrep migrate-mem-atom <atom> --from A --to B` (was
`migrate`) moves the atom, its lessons, and the references they use — NEVER a hand-move (which
drops lessons and collides footnote numbers).

`WM-MIG-01a` **relocation-leaves-a-pointer-not-a-hole** (TRDD-O7PQT5JA) — `--leave-link` makes
the migration a RELOCATION: the source page gains `- [[dest]]` under its `## See also` and the
destination gains `- [[source]]`, BOTH in the same write, per THE LINK LAW (one end alone is a
`link-one-sided` violation). The memory protocol never deletes knowledge, only relocates it, so a
moved fact whose old page says nothing is unfindable to everyone who knew where it used to live.
OFF by default, because `migrate-mem-atom` also serves plain scope moves where no link is wanted.
It `MUST` be REFUSED — before any lock or read, so the refusal costs nothing — when the link would
run DOWN the LOCAL → PROJECT → USER order, since `link-downward-cross-scope` would flag that edge
the moment it landed; an unrecognised scope on either side fails OPEN (not proof of a violation).

`WM-MIG-02` **keep-shared-refs** — a footnote used ONLY by the migrating atom MOVES; a footnote
also cited by another atom on the source STAYS on the source AND is COPIED (renumbered) to the
destination so the moved atom still resolves. This is the only dangling-free reading of "keep
the refs used by other atoms".

`WM-MIG-03` **renumber-on-collision** — moved references are renumbered to labels free on the
destination, rewriting definitions AND inline references together.

`WM-MIG-04` **guard-both-pages-first** — `MUST`: a structural verb (`split-mem-atom`,
`merge-mem-atom`/`-topic`, `migrate-mem-atom`, `delete-mem-atom`) refuses ONLY when it would
leave a `[^N]` reference without its `[^N]:` definition; an uncited page-level lesson
definition (`[^N]:` nothing cites) is a legal, normal shape — the Notes section is mandatory
even when empty — and `MUST NOT` block the verb. Post-build re-proves the result
reference-clean or writes nothing. A delete that removes the last atom citing a lesson is allowed: the definition stays as an uncited page-level lesson, and an atom-level verb MUST NOT remove a `[^N]:` definition from a page it leaves standing, except under the explicit `delete-mem-atom --with-lessons` opt-in (WM-CLI-19). Removing a whole page (`delete-mem-topic`) and merging two byte-identical lesson definitions into one on merge are not deleting knowledge. (GitHub issue 304, TRDD-RMX0IE72).

`WM-MIG-05` **atomic-enough** — `migrate` builds BOTH new page texts in memory, proves them
clean, then writes DEST first, SOURCE second. A crash between the two atomic writes leaves a
recoverable DUPLICATE, never a loss; any validation failure writes nothing ("both pages
unchanged" holds for every refusal).

`WM-MIG-06` **repoint-wikilinks** — a move that removes a slug repoints every `[[wikilink]]` to
it per WM-WIKI-04 so nothing dangles.

`WM-MIG-07` **a-mechanical-repair-must-not-manufacture-recency** — `MUST NOT`: a MECHANICAL
repair — a lossless syntax/format migration that changes no FACT (re-joining keyword phrases,
quoting a `desc:`, normalising a date, fixing a bracket) — bumps `lmd:`. Only a change to WHAT
the page ASSERTS bumps it.

The reason is that `lmd` is not decoration: ranking uses recency as a tie-break, so a
mechanical touch would silently promote every repaired page above genuinely-updated ones. A
corpus-wide repair would then reorder the WHOLE corpus's priority without changing a single
fact — and the damage is invisible, because nothing about the output says the ordering came
from a formatting pass. A repair tool that has to rewrite 1,000 pages must leave the corpus
ranking EXACTLY as it found it.

Corollary for verification: "no `lmd` changed" is a cheap, mechanical proof that a migration
was in fact mechanical. A migration that bumped dates cannot make that claim, so it cannot be
audited as lossless after the fact.

## WM-TXN — the editorial transaction + the verify oracle

`WM-TXN-01` **journaled-crash-safe** — every editorial pass that hand-edits staged markdown
(atomize / repair / split / merge / consolidate / conflict / harvest) rides a journaled,
crash-resumable, hash-guarded transaction (`memory_txn`): it snapshots each source's content
hash, stages writes/deletes, and commits atomically-enough to roll forward or abort cleanly.

`WM-TXN-02` **stale-source-refuses** — `MUST`: a commit whose source page changed since the
transaction began (hash mismatch) is a conflict — the transaction rolls forward or aborts, never
silently clobbers a concurrent edit.

`WM-TXN-03` **verify-proves-no-knowledge-lost** — `MUST`: a commit is gated by the
`memory_edit_verify` oracle, which proves the edit lost NO knowledge — every source lesson's
body survives, every load-bearing body fact survives, no dangling footnote/link is introduced,
merge/split/atomize/repair each satisfy their preservation contract. A pass that cannot prove
no-knowledge-lost ABORTS and flags a human.

`WM-TXN-04` **commit-also-gates-syntax** — `MUST`: the commit ALSO runs the WM-LINT delta gate
(WM-LINT-04) so a hand-edit can never COMMIT a newly-malformed atom, no matter how it was typed.
`verify_*` proves no knowledge lost; the lint delta proves no syntax broken; both are required.

`WM-TXN-05` **fail-open-master-switch** — the whole editor has a master kill gate; when
disabled, no editorial mutation occurs. The gate is fail-open in the sense that an inability to
prove safety blocks the commit, never forces it.

## WM-SEP — separation of powers

`WM-SEP-01` **agent-authors-janitor-reorganises** — `MUST`: an AGENT creates and corrects
CONTENT (writes a page, adds an atom/lesson, supersedes a wrong fact) but never reorganises
structure. The JANITOR reorganises structure and SURFACES contradictions (split / merge /
atomize / conflict / consolidate / harvest passes) but never edits a FACT.

`WM-SEP-02` **one-curator-agent** — the janitor's editorial work is ONE curator agent
(`janitor-memory-subconscious-agent`) that DYNAMICALLY loads exactly one chore skill per
dispatch — never one-agent-per-chore. It runs one pass on the due scope through the WM-TXN
transaction core, proves no knowledge lost, and returns one line + a report path.

`WM-SEP-03` **surfacing-is-not-mutating** — a detector (`wikimem-syntax`, `memory-librarian`,
`memory-scope-leak`) SURFACES a candidate (a malformed page, an aggregation/conflict candidate,
a scope leak) as a drift line and NEVER mutates the corpus; the mutation is a separate,
transaction-gated, verify-proven editorial pass.

`WM-SEP-04` **scope-leak-is-policed-at-write-and-swept** — PROJECT/USER scope is kept free of
machine/user-private data (WM-SCOPE-03/04) at WRITE time by the author and by a lazy
`memory-scope-leak` sweep; a found leak is redacted-in-place (fact kept, private part relocated
to LOCAL) with the WHY recorded as a dated lesson, never deleted.

## WM-UMEM — the private, agent-invisible user-memory subsystem

`WM-UMEM-01` **separate-private-store** — `MUST`: a DISTINCT store at
`~/.claude/projects/<slug>/memory/user-mem/` holds USER-authored private memories — one markdown
file per memory. It is a sibling of the agent corpus, NOT part of the wiki, and its search root
is ONLY ever this dir. It is a memory STORE; it is never deleted or reorganised by any editorial
pass.

`WM-UMEM-02` **agent-invisible-by-construction** — `MUST`: the user-mem hooks use UserPromptSubmit
`decision:block` so a save's text and a search's query NEVER reach the model; confirmations and
results reach the USER only via `systemMessage`. The model learns a memory's content ONLY through
the explicit share gate (WM-UMEM-04).

`WM-UMEM-03` **monotonic-immutable-counter** — `MUST`: memory numbers come from a `.counter`
(flock-guarded) that only ever moves FORWARD; a number is retired-never-reused. The number is the
memory's stable id.

`WM-UMEM-04` **share-is-the-only-injection-gate** — `MUST`: `/janitor-memory-user-share <N>` is
the SOLE path that injects a user-mem memory into model context (via `additionalContext`).
`/janitor-memory-user-add [text]` saves (bare → the previous user message from the transcript);
`/janitor-memory-user-search <q>` searches ONLY this store. The deprecated aliases
(`/to-user-mem`, `/search-user-mem`, `/share-user-mem`) MUST stay recognised-and-intercepted so a
user who types one never leaks — an UNRECOGNISED form is not intercepted and the private text
reaches the model.

## WM-SURF — the proactive surfaces (recall is worthless if only used when asked)

`WM-SURF-01` **auto-recall-default-on** — the UserPromptSubmit auto-recall hook
(`on-prompt-submit-autorecall.py`) surfaces symptom-relevant notes on each prompt by default; it
implements WM-RCL-03 without the agent having to remember to search.

`WM-SURF-02` **session-start-breadcrumb** — SessionStart prints ONE breadcrumb naming the
per-scope note COUNTS + the `memgrep overview <dir>` entry point (`memory_breadcrumb.py`), so a
fresh session learns the 3-scope wikimem exists. It prints counts ONLY, never note content (it
lands in the session prefix, and a PROJECT page is untrusted git input), and prints even while the
heartbeat is disarmed (memory outlives the heartbeat).

`WM-SURF-03` **memorize-nudge** — the `memorize-nudge` detector nudges the agent to WRITE when
code has outrun the wiki (substantive commits since the last memory note), pointing at the WRITE
skill + RECALL-first.

`WM-SURF-04` **correction-advisory** — the PostToolUse `post-edit-memory-correction.py` advises
the correction protocol (WM-LES-05) when an edit looks like it should supersede rather than
overwrite. It ADVISES; it never mutates.

`WM-SURF-05` **record-recent** — `/janitor-memory-record-recent` (skill) is the user-invoked
harvest of recent changes into the wiki — the active counterpart of the passive nudge.

## WM-SCHED — the maintenance scheduler (cadence, cost, and the curator dispatch)

`WM-SCHED-01` **scheduler-not-doer** — the `memory-maintenance` detector is the SCHEDULE layer: it
decides WHICH editorial chore is due for WHICH (scope, root) and dispatches the ONE curator agent
(WM-SEP-02) via a bare `[janitor-memory-<chore>]` marker; it never edits the corpus itself.

`WM-SCHED-02` **per-day-rate-keys** — each chore (consolidate / split / conflict / repair /
harvest / atomize) has a per-day rate key in `memory_settings` that `interval_s` turns into a
cadence (0 ⇒ OFF). The chores are OFF BY DEFAULT (USER cost decision 2026-06-30); a user opts in
via `/janitor-memory-frequency`. A conformance reader MUST NOT treat "OFF by default" as "unused
and removable".

`WM-SCHED-03` **zero-LLM-precheck** — before dispatching an expensive agent,
`memory_content_precheck` decides whether the chore has actual work on the corpus (oversize for
split, structural malformation for repair, free-prose for atomize, un-mirrored buffers for
harvest, a real conflict for conflict) — so a due-but-empty chore costs no tokens. Zero LLM is
the invariant; "stat-only" is not — split's atom half shells out to `memgrep lint` (WM-SCHED-06),
which is ~40 ms for a whole scope root and still nowhere near an agent dispatch.

`WM-SCHED-06` **split-owns-both-scales** — the `split` chore covers BOTH an over-cap PAGE
(`split_max_bytes`) and an over-budget ATOM (WM-LINT-03). One marker, two scales of the same
job: something is too big and must become several smaller things of the same kind. The atom
half `MUST` be detected by asking `memgrep lint` for `atom-oversized` rather than by
re-implementing the budget or the atom segmentation — a second copy of either is a gate and an
arbiter that can disagree, which is the janitor#227 failure (a chore dispatching work its
arbiter cannot confirm re-dispatches forever). A conformance reader `MUST NOT` add an eighth
intervention for this: a new bare marker is unknown to any session running an older cached copy
of the heartbeat-protocol rule, so the fire would print a token nobody acts on.

`WM-SCHED-04` **dispatch-fingerprint** — a corpus fingerprint recorded at dispatch time prevents
re-dispatching an unchanged corpus to the same chore (bounded, no-churn — mirrors the general
self-heal convergence rule).

`WM-SCHED-05` **index-health-produces-work** — the `memgrep-index-health` detector surfaces a
corrupt/stale SQLite sidecar as a support ticket (the repair curator's motivating producer); the
index is regeneratable (`reindex`) but is repaired, never used as a reason to delete the corpus.

## WM-HARV — harvest and the raw-buffer / curated-wiki coexistence

`WM-HARV-01` **two-note-populations** — the corpus holds RAW harness buffer notes (written by the
platform `# Memory` directive) AND CURATED wiki pages (authored via the verbs). Both are memory;
`is_curated_wiki_page` discriminates them.

`WM-HARV-02` **harvest-mirrors-never-moves** — `MUST`: the HARVEST pass MIRRORS a raw buffer note's
knowledge INTO the curated wiki (coexistence), tracked by a per-(scope,root) harvest WATERMARK
(`memory_settings.harvest_*`) so an unchanged buffer note is not re-harvested. Harvest preserves —
it never deletes the raw note as a side effect (the `memory_edit_verify.harvest_preservation_ok`
oracle proves every raw note was mirrored before any reduction).

`WM-HARV-03` **MEMORY.md-is-a-deprecated-stub-not-the-index** — see WM-MNT-04; a harvest MUST NOT
reduce `MEMORY.md` until every memory it pointed at is proven mirrored.

## WM-BOOT — bootstrap and the simple agent-facing skills

`WM-BOOT-01` **bootstrap-once** — `/janitor-memory-bootstrap` (skill) stands up a project's wikimem
(the overview/hub scaffolding) ONCE; it is idempotent and never overwrites existing pages.

`WM-BOOT-02` **simple-skills-are-the-main-agent-surface** — `/janitor-memory-{recall,write,update}`
are the SIMPLE authoring skills a MAIN agent uses directly (create/update a page, recall by
symptom); the heavier transaction-gated editorial chores (WM-SEP-01/02) are the curator's, not the
main agent's. Both surfaces route through the verbs (WM-AUTH-01).

## WM-CHK — conformance checks (who verifies what)

`WM-CHK-01` **memgrep-tests** — `scripts/memgrep`'s cargo suite asserts the write verbs
synthesise the WM-ATOM-02 / WM-LES-01 grammars, the WM-LINT-02 checks fire on crafted-bad and
pass crafted-good pages (incl. the inline-code FP), and `migrate` satisfies WM-MIG (shared-ref
partition, renumber-on-collision, malformed-source refusal, mid-txn abort leaves both pages
intact).

`WM-CHK-02` **editor-oracle-tests** — the `memory_edit_verify` Python suite asserts WM-TXN-03:
merge/split/atomize/repair preserve every lesson body + load-bearing fact, introduce no dangling
ref, and canonicalise retired `[[links]]`.

`WM-CHK-03` **commit-gate-test** — `test_memory_txn_cli` asserts WM-TXN-04 / WM-LINT-04: a
hand-edit that INCREASES a blocking lint class is rejected; a pre-existing violation carried
forward is NOT rejected.

`WM-CHK-04` **verb-block-conformance** — a check `MUST` extract the `@spec:memgrep-verbs` block
and assert `memgrep`'s dispatch (main.rs) accepts EXACTLY those verbs — the platelet that keeps
this spec from drifting from the CLI (janitor's to build, mirroring 3P-CHK-03).

`WM-CHK-05` **rule-floor** — the recall RULE `MUST` stay under the shipped-rules context-floor
cap (bulky detail in `rules/references/`); a rule that balloons past the cap is a
`test_rules_installer` failure. (WM-META-02 is why the detail belongs in the reference, not the
rule.)

`WM-CHK-06` **user-mem-privacy** — the user-mem test suite asserts WM-UMEM-02/04: a save/search
prompt is `decision:block`-erased (never reaches the model), `/janitor-memory-user-share` is the
only path using `additionalContext`, and every deprecated alias stays intercepted (no leak).

`WM-CHK-07` **scope-migration-guards** — `migrate_memory_scope` tests assert WM-SCOPE-10: the
privacy classifier flags private notes, the ownership guard refuses an out-of-repo write, and a
plan stale against a re-classify is rejected.

`WM-CHK-08` **completeness-is-maintained** — per WM-META-05, when a memory file/store/verb/detector
is ADDED to the implementation, a clause `MUST` be added here (MINOR bump) rather than the code
left un-specified. A code-vs-spec inventory drift is a gap to file, never a deletion to make.

## WM-MNT — maintenance

`WM-MNT-01` **living** — this file is MAINTAINED and NON-archived; a living spec cannot be an
archived TRDD.

`WM-MNT-02` **change-authority** — the load-bearing invariants (WM-RCL-01 recall-by-symptom,
WM-LES-06 never-delete, WM-SCOPE-03 the write gate, WM-SEP-01 the separation of powers) are the
system's constitution; any change to a `MUST` bumps `spec-version` per WM-VER-01.

`WM-MNT-03` **keep-it-greppable** — every clause `MUST` keep its `` `WM-<FAMILY>-NN` `` anchor +
a bold key-phrase at the line start, and WM-GREP `MUST` list every family. A new clause takes
the next free NN in its family (never a reused id, per WM-VER-03).

`WM-MNT-04` **memgrep-is-the-index** — the corpus index is memgrep's SQLite sidecar and ONLY
memgrep's; `MEMORY.md` is a deprecated stub — no agent adds pointers to it, loads it as an
index, or hand-trims it (hand-trimming the old ever-growing index is what corrupted the corpus
and moved the index into memgrep).
