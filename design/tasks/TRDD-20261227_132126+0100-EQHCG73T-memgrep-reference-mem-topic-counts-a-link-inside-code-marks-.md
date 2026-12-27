---
trdd-id: EQHCG73T
title: memgrep reference-mem-topic counts a link inside code marks as a link and its dry run hides the refusal
column: backburner
status: tasked
created: 2026-12-27T13:21:26+0100
updated: 2026-12-27T13:21:26+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: bugfix
min-approval-requirement: none
scope: project
project-id: ai-maestro-janitor
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-12-27T13:21:26+0100
---

# memgrep reference-mem-topic counts a link inside code marks as a link and its dry run hides the refusal

Found on 2026-12-27 while repairing the last link findings of the PROJECT memory (TRDD-M1TUVX22). All of it was seen by running memgrep from the installed build and by reading the source on branch feat/issues-next at 9d87d9b87.

## What is wrong

1. `already_links_to` in scripts/memgrep/src/mem_reference.rs (line 44) searches the page text for the link name in double brackets. A link inside code marks matches, although `lint` and the write gate do not count it: the gate takes its links from `md::build_context(...).links` (pre_write.rs, `refuse_introduced_one_sided_links`).
2. Both pages name each other in code marks: `reference-mem-topic` prints "already linked" and changes nothing. `update-mem-topic` refuses to take the code marks off either page, because the other page has no real link. The refusal and the lint finding both send the reader to `reference-mem-topic`. No single command repairs the pair.
3. Only one page names the other in code marks: `reference-mem-topic` adds a link to the other page only, and the gate refuses that as one-sided. The refusal names the command that was just run.
4. `--dry-run` returns before the gate, so it prints "would link" and exits 0 for a call that is then refused.

## Workaround used

Turn the mention into plain text on both pages with `update-mem-topic`, run `reference-mem-topic` once (it then writes both links together), and put the link back into the annotated bullet.

## Fix

`already_links_to` asks the same parser as the gate whether the page holds a real link to the target, so a mention in code marks, a comment or a fence does not count. Its two call places (`ensure_topic_link`, and line 319 for `reference-mem-atom`) then add the missing real link on each page. `--dry-run` runs the gate over the proposed text before it prints, and reports a refusal with a non-zero exit.

Open point to check before building: `md::build_context` resolves names through frontmatter `name:` and the file stem, and an alias link must still count, so compare the parsed link target with `page_link_name` and not with the raw text.

## Acceptance

- [ ] A test with both mentions in code marks: one call adds a real link to both pages
- [ ] A test with one mention in code marks: one call adds a real link to both pages
- [ ] A test with an existing plain link and an existing alias link: still "already linked", no change
- [ ] The same three cases for `reference-mem-atom`
- [ ] A test where the gate refuses: `--dry-run` exits non-zero and prints the refusal
- [ ] Each new test fails when its part of the fix is put back to the old code

## Approval log

- 2026-12-27T13:21:26+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
