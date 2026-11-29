---
trdd-id: 9RCOIION
title: Secret shield KNOWN-MISSES lists the openssl, aws configure and unlabeled token shapes still visible
column: testing
status: tasked
created: 2026-11-29T17:51:44+0100
updated: 2026-11-29T20:07:22+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: security
min-approval-requirement: none
scope: project
project-id: ai-maestro-janitor
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-11-29T17:51:44+0100
implementation-commits: [d2493753c, a06f46ae0]
---

# Secret shield KNOWN-MISSES lists the openssl, aws configure and unlabeled token shapes still visible

Source: janitor#383 (core issue: Emasoft/secrets-shield-core#7). Seven probed shapes and two names are on no card and not in hooks/secret-shield/KNOWN-MISSES.md: openssl enc -k <value>, aws configure set aws_secret_access_key <value>, five unlabeled non-40-char tokens, the names PGPASSWORD and session=<value>. TRDD-0UVFDPQP and TRDD-Q6LPJTPO cover the rest. Fix: add the shapes and names to the Q6LPJTPO target catalog with the maintainer decisions from the issue comment; add KNOWN-MISSES entries with reasons for shapes left visible; after secrets-shield-core#7 lands, re-vendor patterns.ts and name the newly hidden shapes in the changelog; check whether scripts/shield_scan reads values through the same redaction path. Evidence: reports_dev/issue-triage/20261129_160633+0100-triage.md.

## Approval log

- 2026-11-29T17:51:44+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
