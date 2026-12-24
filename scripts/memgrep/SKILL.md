# memgrep — markdown-aware grep

`memgrep` is `grep`/`rg` for markdown: walks a tree (gitignore-aware), matches a **regex** per line, prints `path:line:col:text`. **All your grep muscle memory works** — `-i -w -n -l -c -e PATTERN [PATH…]`, `--json`, `--hidden`. Five rules cover the rest: (1) every matcher value is a regex; (2) grep-equivalent flags keep their name; (3) numeric/version ranges use pip syntax (`>=1.2,<3.5`); (4) wildcards are `*`; (5) different flags AND-narrow, comma-lists OR-widen.

## Structural filters (the net-new surface)
- **code:** `--no-code` (drop code-block false positives) · `--code` · `--code-lang py,rs`
- **headings:** `--heading` · `--level 2`|`2..3`|`>=2` · `--in REGEX` (section + subsections) · `--num 1.2`|`1.2.*`|`>=1.2,<3.5` · `--depth N`
- **inline:** `--bold`/`--italic`/`--code-span`/`--strike REGEX` · `--class a,b`/`--class-all` · `--span-class c` · `--list`/`--no-list`
- **gfm nodes:** `--node table,quote,math,url,image,html,svg,footnote` · `--no-node …` · sugar `--table` etc.

## Boolean queries — `--where 'EXPR'`
Each `--flag v` above is the predicate `flag "v"` (negatives via `not`); compose with `and`/`or`/`not` + `( )` (juxtaposition = and). `--where`-only file-level predicates: `path "**/g"`, `name "*.md"`, `fm.KEY "v"` (smart glob/range/regex), `links-to "note"`/`linked-from "note"` (link semijoin = SQL JOIN). `--where` is the whole query — don't mix it with the flags.

## Memory subcommands (command reference)

| Subcommand | What it does |
|---|---|
| `recall "SYMPTOM" <memdir>` | rank notes AND body **ATOMS** by symptom match, best first → one lean TAB row each: `<lmd>⇥<locator>⇥<description>` (locator = the bare atom id for an atom, the path for a page). A TRIAGE list — no bodies, no lessons. Query the QUESTION's words, not the answer's |
| `recall <ATOM-ID> <memdir>` | the **second hop**: exact-id lookup returning that ONE atom in full (body + its `[^N]` lessons + see-also). This is what makes the lean listing cheap — scan ids, then pay for exactly one atom. A whitespace-free query that matches no atom id falls through to an ordinary symptom search |
| `recall-mem-topic "SYMPTOM" <memdir>` | non-deprecated named spelling of `recall`'s hop 1 (same code path) — say the hop instead of relying on the query's shape to imply it |
| `recall-mem-atom <ATOM-ID> <memdir>` | non-deprecated named spelling of `recall`'s hop 2 (same code path) |
| `prose "<question in prose>" <memdir>` | semantic atom recall — EVERY atom in scope is scored by the Jev decision model; atoms answering YES at/above the threshold (default `--threshold 0.9`) print as the same triage rows `recall` uses. **COST: this method SPENDS MONEY** (model scoring per atom — cheap but never free) — use ONLY when no pattern/keyword can express the question; `recall` (key-phrase ranking) is the FREE method and the standing default. PRIVACY: each atom's full scored text (desc + keywords + body + its lessons) is SENT to the scoring backend per query — a gateway backend (`$JEV_GATEWAY_URL`) keeps the traffic in your own infrastructure. These are two completely different recall methods: grep-by-keyword (free, local) vs prose-by-meaning (paid, remote) |
| `find "<query>" <memdir>` | note-level `+`/`-`/wildcard/phrase keyword search (see below); `--only-notes` searches the lessons instead of pages |
| `find-claude-mem-ref <buffer.md> <wikidir>` | list every wiki ATOM harvested FROM a Claude-memory buffer file → `path#atom-id\t<source-hash>` (the harvest provenance back-reference; see Atoms below) |
| `find-trdd <TRDD-ID> <wikidir>` | the reverse provenance hop: list every ATOM whose `trdd:` cites that card → `path#atom-id\t<stored-citation>`. `TRDD-M7BZ4X1Q`, `#M7BZ4X1Q` and the bare 8 chars all resolve. Use it when a decision CHANGES — it enumerates the atoms still asserting the old answer, instead of recalling by symptom and hoping they surface |
| `index <memdir>` / `reindex <memdir>` | build the persistent SQLite query index `.memgrep/index.db` (gitignored, git-incremental — re-parses only changed files); `--full` rebuilds from scratch. Indexes pages, `[^N]` lessons, AND body atoms |
| `index --markdown <memdir>` | the legacy doc-generator → `memory-index.md` (per-note title+summary+tags+TOC+backlinks); add `--write` to write the file instead of stdout |
| `links --broken\|--orphans\|--to N\|--from N` | link graph / semijoin over the corpus |
| `lint <memdir>` | deterministic, FP-free note-integrity check — footnote balance (every `[^N]` ref has a `[^N]:` def and vice-versa), the bidirectional LINK LAW (A links `[[B]]` ⟹ B links back), and required fields (`ocd`/`lmd`/`description` + a `## Notes and lessons learned` section). Prints `path:line — what is wrong`; exits non-zero on any violation (usable as a pre-commit / write-skill gate) |
| `fact [--cat/--comp/--session/--kind/--since/--until]` | query one-fact-per-line memory lines; `--with-notes` (OFF by default here) appends matched files' lessons |
| `validate <memdir>...` | the index-safety CHECK — see "Validating the index" below before reaching for `reindex` |
| `atom <ID> <memdir>` | print ONE atom's full record (content + resolved `[^N]` footnotes) by id — the same record `recall <ATOM-ID>` returns, callable directly when the id is already known |
| `atom-page <ID> <memdir>` | print the path of the wikimem page that CURRENTLY holds an atom id (an atom can move via `migrate`) |
| `overview <memdir>` | print the `<project>-overview.md` navigation entry page |
| `new-mem-atom --page P --keywords K [--desc D] [--supersedes ID]` (body on stdin; was `add-atom`) | author a memory ATOM into an existing page — id/dates/syntax synthesised, so a malformed atom is impossible. The sanctioned way to add a fact; never hand-author the `^id [...]` marker. `--supersedes ID` is the LESSON-FREE correction path (WM-LES-09): the named atom is retired (`status: superseded, superseded-by:<new-id>`) and moved verbatim below `## Superseded` in the same transaction — use it for a clean update where nothing went wrong; use `add-lesson --supersedes` instead when the correction DOES record a mistake |
| `update-mem-atom --lesson --page P --atom A --keywords K` (DO-NOT/BECAUSE/DO on stdin) | `--lesson` folds `add-lesson` into `update-mem-atom` as an alternate mode — `--atom` names what it corrects/annotates, `--supersedes`/`--retire-atom` take on their `add-lesson` meaning. `add-lesson` itself stays live |
| `new-mem-topic --tier hub\|aspect\|component --name N --description D --type PAGE_TYPE [--scope S]` (was `new-page`) | scaffold a new wikimem page with valid frontmatter + the mandatory `## Notes and lessons learned` section (refuses to overwrite). **No `--path`** — the destination is `<scope root>/<name>.md`, so relocating a root via `WIKIMEM_*_SCOPE_PATH` needs no call-site change. Content-CREATE mode: `--content-file F` or `--content -` supplies the COMPLETE page (no scaffold) through the same write gate, still refusing an existing page |
| `add-lesson --page P --atom A --keywords K [--desc D] [--supersedes]` (DO-NOT/BECAUSE/DO on stdin) | author a `[^N]` lesson anchored to an atom's body; `--supersedes` embeds that atom's CURRENT verbatim body as a trailing `SUPERSEDED BODY:` block — the correction protocol, never a delete/overwrite |
| `update-mem-topic --page P --old-file O --new-file N [--base-sha256 H]` (was `edit`) | the sanctioned replace-X-with-Y primitive for a page's existing text — locked, CAS-checked, refuses on ambiguity or staleness. Text inside a `SUPERSEDED BODY:` copy or a `## Superseded` section is never matched or replaced: it is frozen history (#337). The ONE sanctioned edit path for prose already on a page; never hand-edit wikimem markdown |
| `update-mem-atom --page P --atom A [--desc D] [--keywords K] [--dry-run]` (new body ONLY via `--body T` / `--body -` / `--body-file F`) | rewrite ONE atom's body/desc/keywords in place — id, `ocd`, `type` untouched, a new body that drops a `[^N]` citation an atom's lesson relies on is REFUSED, naming the citation (write it into the new body to keep it) (#337). Omitted `--desc`/`--keywords` keep the current value. Stdin without a body flag is IGNORED — a placeholder heredoc beside `--desc` can no longer silently replace the body. A call that changes nothing (no body flag and no `--desc`/`--keywords`/`--trdd`/`--status`) is REFUSED with a non-zero exit (#322) |
| `replace-mem-topic --page P (--content-file F \| --content T \| --content -) [--retire-atom ID] [--base-sha256 H]` | replace a page's COMPLETE content in one gated write — the caller's bytes ARE the page (frontmatter included); NO preservation/regeneration/lmd-bump. Refuses when the page doesn't exist. `--retire-atom` (repeatable) declares dissolved atom ids so re-minting one stays legal once |
| `delete-mem-topic --page P --force [--dry-run]` | retire a PAGE to `.trashcan/` — NEVER unlinks (RULE 0). `--force` is mandatory and also overrides the inbound-wikilink refusal |
| `delete-mem-atom --page P --atom A [--with-lessons\|--keep-lessons] [--dry-run]` | remove one atom, renumbering the `[^N]` footnotes that follow it; `--with-lessons` also deletes its lesson definitions, `--keep-lessons` keeps definitions shared with another atom |
| `move-mem-atom --page P --atom A [--dry-run]` | move one atom inside its page, above the link sections, `## Superseded` and the Notes; id, lessons and links are kept (each link stays in its section as a bare bullet) |
| `merge-mem-topic --from F --into I [--dry-run]` | fold every atom + lesson of `--from` into `--into`, tombstoning the source page (never deleted) |
| `merge-mem-atom --page P --atom A --into I [--dry-run]` | fold atom `A` into atom `I` on the SAME page — `I` survives, keeps its id/`ocd`/`desc`/`type` |
| `split-mem-topic --page P --atoms A,B --into NEW --name N --description D [--dry-run]` | move atoms (with their lessons) OFF `P` onto a brand-new page, wiring `## See also` both ways |
| `split-mem-atom --page P --atom A --at WHERE --desc D [--keywords K] [--dry-run]` | split ONE over-long atom into two on the same page — `--at` is a body substring or a 1-based line number |
| `reference-mem-topic --page P --to T [--dry-run]` | wikilink two pages' `## See also` sections in BOTH directions in one edit — THE LINK LAW |
| `reference-mem-atom --page P --atom A --to T [--dry-run]` | add an inline `[[wikilink]]` inside one atom's body, wiring the reciprocal link on `--to`'s `## See also` |
| `migrate-mem-atom --from F --to T <ATOM> [--base-sha256 H]` (was `migrate`) | move an atom AND its baggage (lessons, refs) between pages, renumbering footnotes; CAS-guarded against a stale read of `--from`. Add **`--leave-link`** when this is a RELOCATION (the fact belongs on another page): it wires `## See also` BOTH ways so the source keeps a pointer instead of a hole — refused when the link would run DOWN the LOCAL→PROJECT→USER order |

### Validating the index — run this BEFORE `reindex`, not after

`memgrep validate <memdir>...` is a NON-healing probe, on purpose: `index`/`reindex`/`recall` all
self-heal on open, so a probe built on any of them always finds the index pristine — even when
something keeps RE-breaking it. Per-root output line: `OK` (clean), `NONE` (no index built yet —
not a defect), `STALE <root> […]` (the binary is NEWER than the on-disk schema — a normal,
harmless state; the next `reindex`/`recall` migrates it forward, nothing is broken), or `FAIL
<root> [MEMGREP-NNN] <reason>` (a real defect — do NOT reflexively `reindex`; look up `MEMGREP-NNN`
in `docs/ISSUE-CODES.md` for the actual repair, because rebuilding is the WRONG fix for some codes).
Exit code is 1 iff any root is `FAIL` — `STALE` alone exits 0.

Every self-repair `index`/`reindex`/`recall` performs in passing is appended to
`<memdir>/.memgrep/self-heal.log` (one `<epoch> <stage> <why>` line per repair). Read it before
assuming a corruption is gone: a repair that keeps recurring means something keeps re-breaking the
index, which is a code bug to hunt down, not a database to rebuild again.

### `recall` / `find` shared flags

`--output basic|medium|full` (**default `basic`** — `basic` is one `<lmd>⇥<locator>⇥<description>` row per hit and nothing else; `medium` adds the atom's body; `full` is the rich record — body + lessons + see-also + keywords — a DEBUGGING layer, not a richer default. Measured end-to-end on the frozen benchmark, `basic` + one hop costs **247 tokens/query against 441** for the old always-rich output, at identical accuracy) · `--with-keywords` (print the recall surface; implied by `full`) · `--with-notes` (append `[^N]` lessons — default ON for `full`, OFF for the lean layers, and an explicit flag always wins) · `--no-notes` (body only) · `--full-notes` (keep each lesson's leading `[…]` metadata prefix; default stripped — URLs/images always kept) · `--sort score|ocd|lmd` (default `score`=relevance) · `--order asc|desc` (default `desc`) · `--since <ISO>` / `--until <ISO>` over `--date-field ocd|lmd` (default `lmd`) · `--top N` (default 10) · `--use-index` (force the SQLite sidecar; auto-used when fresh, else the live walk — results always correct).

Render is token-economical: an inline footnote ref shows as a bare `[9]`; after the body memgrep appends `[9] - <lesson WHY>.` (the on-disk `[^9]`/`[^9]:` form does not leak). OCD/LMD are read from frontmatter `ocd`/`lmd` (aliases `created`/`updated`) or a lesson's `[ocd:… lmd:…]` prefix.

### `find` — the `+`/`-`/wildcard/phrase query DSL

`memgrep find "<query>" <memdir>` ranks whole notes (NOT line grep). The query is ONE whitespace-separated string (quote it): `+TERM` mandatory, `-TERM` exclude, bare `TERM` optional (ranks). A word may use `*` (wildcard, any run: `pro*`, `*debug`); a `"quoted phrase"` matches verbatim WITH the spaces and can itself be `+`/`-` prefixed. A `+`/`-` INSIDE a token is literal — `pro*-debug*` is ONE wildcard term, not `pro*` minus `debug*`. Result = notes with every `+` term and no `-` term, ranked by optional hits. `--only-notes` runs the same DSL over the resolved lessons and returns matching `[N] - …` lessons. Composes with every shared flag above.

### Atoms — per-fact recall (block-properties)

A page BODY is a sequence of **atoms** — the body counterpart of `[^N]` lessons. An atom is OPENED by a
leading **Obsidian block-property marker** `^<id> [key: value, key2: a b c]`
(the [obsidian-block-properties-plugin](https://github.com/Querulantenkind/obsidian-block-properties-plugin)
syntax): the marker line sits ABOVE the fact, and the content BELOW it — until the next marker or a
`#`-heading — is the atom's body. Grammar: **comma → properties** (a `[[wikilink]]` is depth-protected),
**first colon → key/value** (colons in a value are kept), **whitespace → a VALUE ARRAY** (the AI-Maestro
extension — `keywords: a b c` is three values). An atom's body may span multiple paragraphs / tables /
code blocks until the next marker or heading.

`keywords:` is the atom's **recall surface** — the array of search terms that makes a single fact
findable on its own. An optional **`desc:`** prop is a one-line summary slug (`[a-z0-9_]+`, ≤64
chars) that `recall`/`find` append to an atom's result line, rendered `_`→space (stored as the slug,
shown as the phrase) — a DISPLAY field only, never FTS-indexed (keywords is the recall surface).
**An atom owns its notes/lessons/see-also** — tied to it by the INLINE `[^N]`
footnotes its body cites. Those footnote DEFINITIONS are pooled at the page bottom under section
headings, and `recall` GROUPS them by which section defines each: a footnote defined under
`# Notes` prints in a `notes:` group, one under `# Lessons Learned` in a `lessons learned:` group,
and one under `# See also` in a `see also:` group (its def text links out to a related memory/topic).
Only non-empty groups print. `recall` ranks atoms by their keyword surface, interleaves them with page
results, and returns each atom as its **FULL aggregated record**:

```text
path#atom-id — <keywords> — <desc>  # locator + keyword surface + the one-line desc (if present, _→space)
<the atom's main content>          # multi-paragraph / tables / code / math / links
notes: <the [^N] # Notes footnotes its body references, resolved>
lessons learned: <the [^N] # Lessons Learned footnotes, resolved>
see also: <the [^N] # See also footnotes — each links out to a related memory>
```

(`--no-notes` keeps the body, drops the grouped footnotes.) The harvest stamps two more block-props as
provenance — `claude_mem_ref: <buffer-rel-path>` + `claude_mem_hash: <sha256-16>` — and
`find-claude-mem-ref` lists the atoms that reference a given buffer file (with their stored hashes) so a
re-harvest touches only NEW or CHANGED memories. A third provenance prop, `trdd: TRDD-XXXXXXXX`, names
the DECISION the fact came out of — pass `--trdd` whenever a card exists (its absence only warns, since
most of the corpus predates the field), and `update-mem-atom --trdd` back-fills an older atom. It is what
lets a chore demote an obsolete fact to a dated lesson by READING the rationale off `memory → TRDD →
implementation-commits: → git show` instead of inventing one. Authoring a fact as an atom (with its own
history + relations as inline references):

```markdown
^rotate-drain [desc: rotator_drains_busy_account_first, keywords: rotator drain rate-limit oauth, type: reference, ocd: 2026-06-23, lmd: 2026-06-23]
The rotator drains the live account first when near a limit, then rotates to a safe alternate.[^1][^2]

## Lessons Learned
[^1]: [ocd:2026-06-22 lmd:2026-06-23] earlier this drained the alternate first; reversed — the live account hits the cap sooner.

## See also
[^2]: [[token-rotation]]
```

### Examples

```bash
memgrep recall "oauth rotator failed had to log in" <memdir>     # symptom recall + lessons + atoms
memgrep prose "which memory covers the review fork spawn rule?" <memdir>  # semantic recall — every atom scored by the model (⚠ atom bodies leave the machine; gateway keeps them in-infrastructure)
memgrep recall "rotator" <memdir> --since 2026-06-01 --sort lmd  # recent, newest-modified first
memgrep find "+rotator +keychain -widget" <memdir>               # AND two terms, exclude one
memgrep find '+"old approach" retry' <memdir>                    # mandatory phrase + optional ranker
memgrep find "+max_retries" <memdir> --only-notes                # search ONLY the lessons-learned
memgrep find-claude-mem-ref feedback_oauth.md <memdir>           # atoms harvested from a buffer file
memgrep find-trdd TRDD-M7BZ4X1Q <memdir>                         # atoms produced BY a decision (provenance, in reverse)
memgrep reindex <memdir>                                         # refresh the SQLite query index (pages+lessons+atoms)
memgrep index --markdown --write <memdir>                        # regenerate memory-index.md
memgrep lint <memdir>                                            # structural integrity gate (prints ERROR/WARN/INFO; exit≠0 on ERROR)
memgrep lint <memdir> --min-severity warn                        # …raise the bar: also gate on WARN (link law, oversized atoms)
memgrep overview <memdir>                                        # print the <project>-overview.md navigation entry page
```
