---
trdd-id: K1MH0BNU
title: Move the validator pin from v5.23.1 to the current release and decide the five pipeline drift warnings
column: backburner
status: tasked
created: 2026-12-27T16:22:34+0100
updated: 2026-12-27T16:22:34+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: infra
min-approval-requirement: none
scope: project
project-id: ai-maestro-janitor
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-12-27T16:22:34+0100
---

# Move the validator pin from v5.23.1 to the current release and decide the five pipeline drift warnings

Taken over from TRDD-CWKM5218 and TRDD-KCU6QCAP on 2026-12-27.

- The pin is v5.23.1 in .cpv-version, ci.yml and release.yml; publish.py reads it from .cpv-version. The current release of Emasoft/claude-plugins-validation is v5.39.8 (2026-12-25).
- By the closing note of its issue 243, the integrity check that failed under uvx is fixed since v5.33.1. publish.py only permits the variable PLUGIN_SKIP_GITHUB_INTEGRITY (line 1758); whoever publishes sets it. Stop setting it once one run without it passes.
- The CI run of 3.13.5 (51978011484) shows five warnings RC-PIPELINE-DRIFT-001: .ruff.toml is missing although .mega-linter.yml points at it, and .mega-linter.yml, cliff.toml, git-hooks/pre-push and scripts/cpv_network_resilience.py differ from the standard. For each file: take the standard, or record why ours differs.
- TRDD-W5GXPT7T and TRDD-A892GZLP (track the reports folder again) wait for a validator of 5.25.0 or later.

publish.py cannot be edited at the moment, because the bug scan of the commit hook stops part-way on it. The pin does not need that. Two things there do: a comment that quotes the wording of v5.23.1 (line 391, check that the wording is unchanged) and the permission in line 1758.

## Acceptance

- [ ] The new pin stands in all three places, and a strict run on a clone shows no blocking finding
- [ ] One validate run passes without the integrity exemption, and no release sets it any more
- [ ] Each of the five drift warnings is gone or has a written reason

## Approval log

- 2026-12-27T16:22:34+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
