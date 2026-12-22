---
trdd-id: RL1VJ5FP
title: memgrep allows USER links to symlink-published PROJECT pages and the spec allows naming a private note in plain text
column: testing
status: tasked
created: 2026-12-11T10:35:45+0100
updated: 2026-12-22T13:14:18+0100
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
approval-datetime: 2026-12-11T10:35:45+0100
---

# memgrep allows USER links to symlink-published PROJECT pages and the spec allows naming a private note in plain text

## Owner rules 2026-12-11 (verbatim)

"in the wikimem privacy is regulated in accord with the scope. user scoped wikipages cannot link local scoped wikipages or project scoped wikipages (unless they are published as user scoped with the symlink). projec scoped wikipages can link to user scoped pages, but cannot link to local scoped pages. and local scoped pages can link to everything, both user and project scoped."

"yes, an user wikimem page can contain any content unless it is about undisclosed informations about the project or the user local machine."

## Work

1. GitHub issue 436: installed memgrep (e92f82c) reports link-downward-cross-scope for a USER page linking to a symlink-published PROJECT page. Reproducer in the issue. Check the unreleased source too.
2. Spec WM-LINT-05 says "never publish the name" for a LOCAL target from USER. Align it with the second owner rule: a plain-text mention from a USER page is allowed unless it discloses private information. The link stays forbidden.

## Approval log

- 2026-12-11T10:35:45+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
2026-12-22: fix bbad0206a is in v3.12.0 through v3.13.2, but memgrep on this machine is still 0.3.0 e92f82c (2026-11-16), so the fix is released and not installed here. A plugin update never replaces that binary. Next: reinstall it from scripts/memgrep when CPU is at most 70, then run the issue 436 reproducer against the installed binary. Stays in testing until then.

## Notes 2026-12-11

Owner (verbatim): "user scoped wikimem pages are about knowledge that is either shared by the project scope wikimem pages (with the publish option) or about informations that are useful to be shared with all projects, for both the claudes of the various projects and the users of the development groups."
Also to change: spec WM-AUTH-02a and the USER to PROJECT row of WM-LINT-05 give no published-page exception. WM-NOTE-10 class 4 already allows a code-spanned [[x]] pointer to a published page; settle how the back link works. The unreleased write gate (refuse_introduced_downward_links, pre_write.rs:294) classifies the resolved target path, so it will likely refuse such a link too (inferred, not run): fix before release. The issue 436 reproducer used a hand-made symlink and no publish-globally field.
Not started: needs a memgrep build and tests, and load is far above 40. Start when load is at most 40; spec and code change together.

## Notes 2026-12-12

- Code fixed in bbad0206a (memgrep lint and write gate; unreleased, 2 .rs files). Spec WM-AUTH-02a and WM-LINT-05 updated. NOT done, owner to confirm: (a) the verb pair guard guard_downward_cross_scope still refuses a USER/published-PROJECT pair (merge/split move content), needs its own card; (b) policy: any .md symlink directly in a scanned USER root counts as published, no publish-globally field needed; the mirror and plugin-data stores are not scanned; (c) WM-NOTE-10 back-link question unsettled. UBS critical on the staged set is the panic! at memory.rs:6584 (rule_sev), pre-existing and outside this change. Tests re-run by the main agent 2026-12-12: 9 passed (lint, gate, pair-guard control, scan). Plain-text mention clause is spec-only: no lint test backs it yet.
