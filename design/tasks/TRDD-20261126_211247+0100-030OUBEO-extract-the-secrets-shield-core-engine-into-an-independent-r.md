---
trdd-id: 030OUBEO
title: Extract the secrets-shield core engine into an independent Rust project that the janitor and reports-sanitizer plugins both install
column: backburner
status: tasked
created: 2026-11-26T21:12:47+0100
updated: 2026-11-26T21:12:47+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: refactor
min-approval-requirement: none
scope: project
project-id: ai-maestro-janitor
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-11-26T21:12:47+0100
---

# Extract the secrets-shield core engine into an independent Rust project that the janitor and reports-sanitizer plugins both install

Owner order 2026-11-26 (verbatim): "remember that the reports-sanitizer plugin must use internally the same secret scan engine of the janitor plugin (that is: secrets-shield), to avoid duplicating efforts uselessy. The secrets-shield core engine of both plugins should be maybe published as an independent rust project, so both plugins can install and use it."

State today: report-sanitizer vendors the janitor's TypeScript core (hooks/secret-shield) byte for byte, pinned by hooks/secret-shield/UPSTREAM.json and synced by scripts/sync_core.py, and runs it under bun through shield_bridge.ts. So there is one engine, copied, not two implementations. The janitor's scan skill (TRDD-BAQB9SYO) already allows Rust only where measured hot.

Open questions before design: (1) port the whole core to Rust, or ship the TypeScript core as its own package first and port only the measured hot paths; (2) distribution (cargo crate plus prebuilt binaries per platform, installed by each plugin at first use, version-pinned); (3) how the live janitor hook keeps its latency budget if it calls a binary instead of an in-process module; (4) one test corpus shared by both consumers.

## Acceptance
- [ ] design decision recorded on this card (language, package, distribution, pinning)
- [ ] the engine lives in its own repository with its own tests and release
- [ ] janitor and reports-sanitizer both consume the released engine; neither carries a vendored copy

## Approval log

- 2026-11-26T21:12:47+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
