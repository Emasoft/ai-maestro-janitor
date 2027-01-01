# FNPDFZWU increment 2c: exemption list for the commit and range secret scans (main-agent spec, 2026-11-18)

WHY: the range scan refuses J own history (17 findings in 8 unpushed commits, all in secret-shield test files, spec and bench corpus). The main agent shape-checked all 17 without printing values: no real-looking value (low entropy, AWS documentation EXAMPLE keys, or no literal value of the cookie length). Every project with secret-shaped test fixtures hits the same wall, so increment 3 needs this too.

## Rules (all binding)
1. List file: `.janitor-secret-allow` at the repo root, tracked. One entry per line, TAB separated: `<kind>` `<path>` `line:<sha256 hex of the line text, no newline>` or `blob:<full git blob oid>` `<reason, non-empty>`. Lines starting with # and blank lines are ignored. Any other malformed line: exit 2 (fail closed), naming the line number only.
2. Exempts FILE BLOB findings only. Never a commit message, release notes, CHANGELOG text or any --message-file input: those stay un-exemptable (git-cliff publishes them).
3. Match: a finding (kind, path, line N) in blob B is exempt iff an entry has the same kind and path and either line:<sha256 of line N of B> or blob:<oid of B>. A finding with no line number can only be exempted by a blob entry.
4. Where the list is read from: index scan reads the INDEX version (`git show :.janitor-secret-allow`); range scan reads the list from the TIP commit of the range being scanned (each pushed ref local sha; publish uses HEAD). Never the working tree: an uncommitted list exempts nothing.
5. Disclosure on every run (stderr, no values): `· N finding(s) exempted by .janitor-secret-allow`, and on a separate line `· M of them by entries not present at the base` (index scan: base = HEAD list; range scan: base = the list at the range base, empty when none). Keep the existing pre-existing-in-parent line.
6. Helper: `--print-allow-entries` (with --range or index mode) prints one ready entry line per BLOCKING file finding (line: hash, or blob: oid for a no-line finding) with reason `REVIEW-ME`, and exits 1 if any were printed. It never writes the list and never prints a value.
7. The list file is scanned like any other file.

## Tests (tests/test_range_secret_scan.py or tests/test_staged_secret_scan.py, scratch repos only, fake values built from fragments)
- a list entry for line X does not exempt a planted secret on another line (exit 1)
- a secret in a commit message is never exempt, even with a matching-looking entry (exit 1)
- a list present only in the working tree exempts nothing (exit 1)
- an entry added inside the scanned range is disclosed in the M line
- a malformed list gives exit 2
- a blob entry exempts only that exact blob (an edited file blocks again)
- index mode honours the index version of the list

## Then, for J itself
- Run `--print-allow-entries --range v3.9.8..HEAD`, write `.janitor-secret-allow` with those entries and the reason `secret-shield test fixture or bench corpus; shape-checked by the main agent 2026-11-18, no real-looking value`. Re-run `--range v3.9.8..HEAD` and `--range origin/main..HEAD`: both must exit 0 and show the exempted counts. Note: the list must be COMMITTED before the range scan can honour it (rule 4); the main agent commits. So report the two runs as pending-commit and run them against a scratch clone where you commit the list on a throwaway branch, never in J.
