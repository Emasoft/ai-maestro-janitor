# TRDD-XI10BA5D step D — the PreToolUse tripwire: shell writes to wikimem pages

Status: DISPATCH SPEC (step D, the last implementation step before publish). Amendments from
the spec review are BINDING on the worker, same discipline as step B. AMENDED 2026-09-29 with
the spec-review findings (1 HIGH + 3 MEDIUM + LOWs) — findings 1–4 amend classifiers and shapes,
5–9 fold in as clarifications; the amendment is binding, not advisory.

## The gap this step closes

`scripts/hooks/pre-tool-wikimem-write-path.py` (TRDD-VOWAUVE5, wired in hooks.json:164) already
denies the EDIT-tool write path: `Edit | Write | MultiEdit | NotebookEdit` on any wikimem page
(`*/memory/*.md`, minus the exclusions below), failing OPEN on every uncertainty, deny message
naming the memgrep verbs. Tested in `tests/test_wikimem_write_path_guard.py`.

What nothing covers: **Bash**. `echo x > .claude/project/memory/foo.md`, `sed -i`, `tee`,
`cp src memory/foo.md`, `rm memory/foo.md` — every shell write path is open today. The card's
owner directive (line: "a PreToolUse guard that denies Edit, Write, MultiEdit, NotebookEdit AND
SHELL WRITES to any wikimem memory path, so memgrep is the only writer in practice") and the
Implementation plan (line: "D tripwire exempts memgrep itself, git restores (checkout, stash,
reset, revert, merge, rebase, pull), safe-delete moves and the USER-memory mirror restore; its
deny message names the memgrep verb to use") define step D. THIS SPEC IS THAT WORK.

## The change

Extend `pre-tool-wikimem-write-path.py` — same hook file, same wiring (no hooks.json change, no
new hook process), same `CLAUDE_PLUGIN_OPTION_WIKIMEM_WRITE_PATH_ENFORCED` kill-switch, same
`is_memory_page()` classifier, same fail-open discipline. Add a Bash branch:

```python
if tool not in {"Edit", "Write", "MultiEdit", "NotebookEdit", "Bash"}:
    return 0
...
if tool == "Bash":
    deny = _shell_writes_memory_page(str(ti.get("command") or ""))
    reason = _SHELL_REASON if deny else None
```

`_shell_writes_memory_page(cmd)` returns True only when a WRITE OPERATOR or DESTRUCTIVE COMMAND
targets a path that `is_memory_page()` accepts — or a destination INSIDE a memory tree.

**AMENDMENT A1 (binding — spec review FINDING 1, HIGH): two classifiers, not one.**
`is_memory_page()` requires a `*.md` LEAF, so `cp /tmp/draft.md memory/` (directory destination,
the most natural hand-copy a session attempts) escapes every rule as first written. Add
`_inside_memory_tree(path)`: True when the path CONTAINS a `/memory/` segment or ENDS with
`/memory` (after normalization). The copy/move rules below deny when the DESTINATION satisfies
EITHER classifier and the source is not exempt (memgrep, .maint-staging-internal moves,
mirror-restore). Deletion rules deny on EITHER classifier too (`rm -r memory/` is the
catastrophic shape; a bare-directory `rm memory/` without -r fails anyway, but deny the shape).

**AMENDMENT A2 (binding — FINDING 2, MEDIUM-HIGH): per-segment evaluation.** The parsing
primitive is: split the command on `&&`, `||`, `;`, `|`, and newlines; evaluate EVERY segment
independently. The git-restore and memgrep exemptions apply PER SEGMENT, not per command —
`git checkout x && rm memory/p.md` must DENY (the rm rides no exemption), and `echo x >
memory/p.md && memgrep lint` must DENY (the memgrep segment is irrelevant). Pin git subcommand
detection as the FIRST NON-`-`-PREFIXED TOKEN after `git` in that segment (so `git -C elsewhere
pull` is exempt, not false-denied). The tee rule ("any non-flag token") likewise reads per
segment.

**AMENDMENT A3 (binding — FINDING 3, MEDIUM): quote-stripping.** Strip paired leading/trailing
quotes from candidate paths (redirect targets AND argument tokens) BEFORE classification —
`echo x > ".claude/project/memory/p.md"` must deny; the bare regex misses the quote and
`is_memory_page('"….md"')` fails on the quote characters. Trivially cheap evasion otherwise.

**AMENDMENT A4 (binding — FINDING 4, MEDIUM): tee operand rule + over-deny disclosures.** tee's
FILE operands are ALL its non-flag tokens (tee reads stdin), so deny iff any non-flag token
AFTER `tee` in the same segment classifies (after quote-stripping) as a memory page or inside a
memory tree. This makes `grep foo memory/p.md | tee /tmp/out.md` NOT denied (reading memory,
writing tmp — legitimate) while `echo x | tee -a memory/p.md` denies. State in code comments:
the sed/perl "memory path ANYWHERE in the command" breadth is a DELIBERATE over-deny tradeoff
(`sed -i` plus an unrelated memory-path mention false-positives; accepted), and grep/read-only
`-i` flags are untouched because the rule keys on the `sed`/`perl` COMMAND WORDS — the next
reader must not extend in-place detection to grep.

**AMENDMENT A5 (binding — FINDING 5, LOW): truncate is multi-operand.** `truncate -s 0 a.md
b.md` treats EVERY operand as a target — give truncate the rm-class rule (all non-flag tokens
deny on either classifier); keep last-token destination inference ONLY for cp/rsync/install.

**AMENDMENT A6 (binding — FINDING 7, LOW): mirror-restore fallback shape.** If the source grep
finds no restore script, exempt ANY copy whose SOURCE is under the `ai-maestro-janitor-memory`
mirror dir and whose destination is a memory tree, and say so in the landing report. Note in the
report: the routine restore runs from SessionStart hooks (script-side file ops never cross the
Bash tool boundary — invisible to this hook by construction); the exemption exists for the
manual post-loss restore, which is its only live path.

**AMENDMENT A7 (binding — FINDING 9, NIT): touch note + reason shape.** The touch deny is sound
under the owner contract (creation goes through memgrep); the accepted false-positive cost is an
mtime-only touch of an EXISTING page — record that in the code comment so nobody "fixes" it
later. `_SHELL_REASON` is ONE constant: `_REASON`'s verb menu composed with a shell-specific
opening paragraph — never two maintained verb lists.

1. **Redirections into a memory path**: `>`, `>>`, `2>`, `&>`, `>|`, `<>` immediately followed by
   (optional whitespace) a memory path. MUST NOT match `2>&1` / `>&1` / `> >(cmd)` — a dup target
   is not a path. Match the operator then the path in one pattern, e.g.
   `(?:>>|2>|&>|>\||<>|>)\s*<mempath>` with `>>` before `>` in the alternation.
2. **tee**: `\btee\b` with a memory-path argument (with or without `-a`).
3. **In-place editors**: `\bsed\b` carrying `-i` (any `sed -i`, `sed -i.bak`, BSD `sed -i ''`)
   AND a memory-path argument anywhere in the command; `\bperl\b` carrying `-pi`/`-i` AND a
   memory path. (`ed`, if present: same shape.)
4. **Copy/move INTO a memory page or memory tree** (A1): `cp`, `rsync`, `install`, `dd`
   (`of=<mempath>`), `truncate` (ALL operands, A5), `mv` — deny when the DESTINATION satisfies
   EITHER classifier and the source is not exempt. Destination = last non-flag token for
   cp/rsync/install (GNU `-t DEST` form: also deny when `-t`'s following token classifies).
   For `mv`: deny BOTH directions when either end classifies, EXCEPT when the destination is
   under a `/.trashcan/` directory (the safe-delete flow is sanctioned removal).
5. **Deletion**: `rm`, `unlink`, `shred`, `rmdir` with any argument satisfying either
   classifier (A1: `rm -r <memory-tree>` included).
6. **touch**: a memory-path argument (it manufactures a malformed page — the exact artifact the
   write contract forbids; `memgrep new-mem-topic` is the create path).

`mv` from a memory path to a non-.trashcan destination is also denied (deletion-class; the
sanctioned removal paths are memgrep delete verbs and safe-delete).

ALLOW (no deny, whatever else is in the command):

- Reads: `cat`, `grep`, `less`, `head`, `tail`, `memgrep recall/lint/validate`, any command whose
  memory-path args are read-shaped. A memory path with NO write operator or destructive command
  is untouched — mere mention is never a deny (quoted paths in echo without `>` must NOT deny).
- `memgrep ...` invocations in any form, including heredoc STDIN (`memgrep add-atom --page …
  <<EOF`) — input INTO memgrep is its normal channel; memgrep writes through its own gate.
- **git restores** (the card's list): any segment whose command is `git checkout`, `git
  restore`, `git stash` (pop/apply/checkout), `git reset`, `git revert`, `git merge`, `git
  rebase`, `git pull` — allow that SEGMENT wholesale, even when a memory path appears (A2:
  per-segment; subcommand = first non-`-` token after `git`). (These rewrite pages as VCS state
  restoration; blocking them breaks RULE-0 recovery.)
- **safe-delete**: a destination under `/.trashcan/` (covers `mv … .trashcan/<ts>/…`), and any
  invocation of the safe-delete script (`safe_delete.py`).
- **USER-memory mirror restore**: exempt the janitor's mirror-restore path. The worker MUST grep
  for the mirror-restore implementation (search `ai-maestro-janitor-memory` under `scripts/` and
  the plugin data dir) and exempt (a) that script's filename, and (b) copy commands whose
  SOURCE is under `~/.claude/ai-maestro-janitor-memory/` and destination is the USER memory
  dir. Record the exact exempted identifiers in the landing report.
- Pipelines into a destructive command (`echo x | tee memory/p.md`) — caught: `tee` with a memory
  arg denies regardless of pipeline position.

The Bash deny reason is a NEW `_SHELL_REASON` constant: same opening (memgrep is the only write
path, owner ruling), then the shell-specific line: run the memgrep verb DIRECTLY — never shell-
redirect, pipe, copy or sed into a page; stdin via heredoc INTO a memgrep verb is fine; then the
existing verb menu (reuse `_REASON`'s menu by composing, do not fork-maintain a second verb
list).

## Exclusions carried unchanged

`user-mem/` (the harness buffer's sibling, hand-authored user notes — not wiki pages),
`.memgrep/` (sidecar), `MEMORY.md` / `memory-index.md` (harness index files), `.maint-staging/`
(the txn core's staging — memgrep writes these THROUGH the Edit/Bash path mid-chore). All four
stay excluded from the Bash branch by reusing `is_memory_page()` — one classifier, never two.

## Known ceilings (record, not defects — state them in the landing report)

- Arbitrary interpreters (`python -c 'open(...).write()'`, `node -e`, `osascript`, `awk` prints
  redirected through a variable target) are not statically visible. The regex sees the raw
  string; a write hidden inside interpreted code slips. Backstops: the Edit-tool deny (the same
  hook), `post-edit-wikimem-lint.py` (post hook), and the memgrep write gate itself.
- **AMENDMENT A8 (FINDING 6, LOW) — two more ceiling shapes, same class:** (a) args-via-stdin
  (`find memory/ -name '*.md' | xargs rm` — the rm's targets are statically invisible); (b)
  shell variables (`> "$MEM"`). Name both in the code comment so the record is honest about
  what the tripwire does not see.
- A command that denies and is retried with an interpreter indirection is an ESCALATION the
  post-edit lint still catches on the bytes — the model of defense is layered, not absolute.
- Fail-open everywhere, exactly like the Edit branch: unreadable stdin, unparseable command,
  classifier exception → allow. A confused guard that blocks `memgrep` repairs is worse than a
  missed hand-write.

## Tests (tests/test_wikimem_write_path_guard.py extends; ~15 new)

Reuse the file's `_run`/`_denies` helpers. Every deny asserts the reason names memgrep.

1. `echo x > .claude/project/memory/p.md` denied; `echo x > ".claude/project/memory/p.md"`
   (QUOTED target, A3) denied.
2. Append and stderr forms denied: `>>`, `2>`, `&>`, `>|` (one parametrize) into a memory path.
3. `cmd 2>&1` and `>&1` NOT denied (dup targets).
4. `sed -i s/a/b/ memory/p.md` denied; BSD form `sed -i '' s/a/b/ memory/p.md` (FINDING 8)
   denied; `sed s/a/b/ memory/p.md` (no -i) NOT denied; `perl -pi -e s/a/b/ memory/p.md`
   denied; `grep -i x memory/p.md` NOT denied (grep untouched, A4 boundary).
5. `tee memory/p.md` and `echo x | tee -a memory/p.md` denied; `grep foo memory/p.md |
   tee /tmp/out.md` NOT denied (A4 read-pipe).
6. `cp /tmp/src memory/p.md` denied; `cp /tmp/draft.md memory/` (DIRECTORY destination, A1)
   denied; `cp memory/p.md /tmp/out` NOT denied (copy FROM allowed).
7. `mv anywhere memory/p.md` denied; `mv memory/p.md /tmp/` denied;
   `mv memory/p.md .trashcan/20260929/` NOT denied (safe-delete);
   `uv run scripts/safe_delete.py memory/p.md` NOT denied.
8. `rm memory/p.md` / `unlink memory/p.md` denied; `rm -r memory/` (tree, A1) denied.
9. `touch memory/p.md` denied (A7 comment records the mtime-only false-positive cost).
10. `git checkout -- memory/p.md`, `git stash pop`, `git reset --hard HEAD`, `git pull`, `git
    -C elsewhere pull` NOT denied (wholesale per-SEGMENT exemption, A2).
11. Compound commands deny per segment (A2): `git checkout x && rm memory/p.md` DENIED; `echo x
    > memory/p.md && memgrep lint` DENIED; `rm /tmp/x && git stash pop` NOT denied.
12. `memgrep lint memory/p.md` and `memgrep add-atom --page memory/p.md <<EOF` heredoc NOT
    denied; `cp .maint-staging/t/foo.md memory/foo.md` DENIED (hand-emulating a commit —
    FINDING 8; reason points at the chore skills).
13. Reads NOT denied: `cat memory/p.md`; garbage stdin fails open (extend the existing
    parametrize with a Bash-shaped payload); the knob still disables Bash denial; mirror-restore
    copy (source under `ai-maestro-janitor-memory/`, destination a memory tree) NOT denied —
    build the path from the actual exempted identifier found in the source grep, do not invent
    one (A6 fallback if no script found).

## Constraints on the worker

- ONE reviewed commit; worker FORBIDDEN from git (no add/commit/push).
- Edit only `scripts/hooks/pre-tool-wikimem-write-path.py` and
  `tests/test_wikimem_write_path_guard.py`. Any other file is scope creep — flag it in the
  report instead.
- The Edit-tool branch's behavior must be byte-identical after the change (existing tests stay
  green unmodified).
- Gates: `uv run pytest tests/test_wikimem_write_path_guard.py -q` green; ruff + mypy + pyright
  clean on the touched file; NO test may write to the real memory dirs (paths in tests are
  strings, never real files — the existing suite already runs this way).
- Report: `reports/memgrep-sole-writer/<ts>-stepD-tripwire.md` — landing notes MUST include the
  mirror-restore exemption identifiers found in source, and the ceiling list verbatim.
