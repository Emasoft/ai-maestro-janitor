# Text to add to design/specs/wikimem-memgrep-spec.md (release/next-3.13.4 tree)

Line numbers: the file as read on 2026-12-24. Until parts 1 and 2 are in,
`tests/test_wikimem_spec_drift.py::test_every_verb_is_named_in_the_spec` is red. Part A below is
needed for `test_every_verb_is_named_in_the_skill`.

## 1. WM-CLI-01, the `@spec:memgrep-verbs` block (line 1068)

Insert after the line `delete-mem-atom`:

```text
move-mem-atom
```

## 2. New clause, after WM-CLI-19 (it ends at line 1300, before WM-CLI-20)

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

## 3. WM-CLI-11 (write gate), append at its end (the clause starts at line 1143)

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

## 4. WM-CLI-12 (update-mem-topic), append at its end (line 1165)

On the harness index `MEMORY.md` the verb `MUST` refuse before reading anything and name the helper
`scripts/memory_md_redirect_cli.py`, which repoints the links of merged-away pages (GitHub #386).

## 5. WM-LINT-05, append to the EXCEPTION in the row `USER → PROJECT` (line 1727)

Replace "lint and the write gate share one predicate" with:

lint, the write gate and the pair guard of `reference-mem-*`, `split-mem-topic`, `merge-mem-topic`
and `migrate-mem-atom --leave-link` share one predicate, in both orders of the pair (GitHub #436)

## 6. The paragraph on the `links` flags (lines 1381-1385), append at its end

A link whose target is exactly the word `link` (any case) while no page answers to that name shows
the wikilink syntax in prose: it is not an edge and is never reported broken (GitHub #371).

# Outside design/, not written by me (not in my allowed paths)

## A. scripts/memgrep/SKILL.md, new table row after line 43 (`delete-mem-atom`)

| `move-mem-atom --page P --atom A [--dry-run]` | move one atom inside its page, above the link sections, `## Superseded` and the Notes; id, lessons and links are kept (each link stays in its section as a bare bullet) |

## B. scripts/hooks/pre-tool-wikimem-write-path.py, line 73 (help text, optional)

After "`split-mem-atom` (break up an over-long page or atom)," add: "`move-mem-atom` (lift an atom
out of a footer section),"
