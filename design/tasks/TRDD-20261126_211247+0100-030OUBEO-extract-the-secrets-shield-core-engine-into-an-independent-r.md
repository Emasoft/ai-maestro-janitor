---
trdd-id: 030OUBEO
title: Extract the secrets-shield core engine into an independent Rust project that the janitor and reports-sanitizer plugins both install
column: dev
status: tasked
created: 2026-11-26T21:12:47+0100
updated: 2026-11-27T10:01:37+0100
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
implementation-commits: [e3f0db83e]
---

# Extract the secrets-shield core engine into an independent Rust project that the janitor and reports-sanitizer plugins both install

Owner order 2026-11-26 (verbatim): "remember that the reports-sanitizer plugin must use internally the same secret scan engine of the janitor plugin (that is: secrets-shield), to avoid duplicating efforts uselessy. The secrets-shield core engine of both plugins should be maybe published as an independent rust project, so both plugins can install and use it."

State today: report-sanitizer vendors the janitor's TypeScript core (hooks/secret-shield) byte for byte, pinned by hooks/secret-shield/UPSTREAM.json and synced by scripts/sync_core.py, and runs it under bun through shield_bridge.ts. So there is one engine, copied, not two implementations. The janitor's scan skill (TRDD-BAQB9SYO) already allows Rust only where measured hot.

Open questions before design: (1) port the whole core to Rust, or ship the TypeScript core as its own package first and port only the measured hot paths; (2) distribution (cargo crate plus prebuilt binaries per platform, installed by each plugin at first use, version-pinned); (3) how the live janitor hook keeps its latency budget if it calls a binary instead of an in-process module; (4) one test corpus shared by both consumers.

## Acceptance
- [ ] design decision recorded on this card (language, package, distribution, pinning)
- [ ] the engine lives in its own repository with its own tests and release
- [ ] janitor and reports-sanitizer both consume the released engine; neither carries a vendored copy
- [ ] Phase decision 2026-11-27 (main-agent@ai-maestro-janitor, Fable advisor consulted): PHASE 1 now: new public repo Emasoft/secrets-shield-core holding the existing TypeScript core as-is (hooks/secret-shield and scripts/shield_scan from janitor 4153503e, which equals HEAD for those paths), its tests, upstream LICENSE (MIT, Singh-AP/awesome-claude-mods) and NOTICE carried over, a tagged release, trufflehog before the first push. Consumers are repointed only after the reports-sanitizer publish lands. PHASE 2 (Rust) is gated: the core uses 10 lookaround or backreference constructs, which Rust's regex crate lacks (needs fancy-regex or rewritten patterns, a behaviour-drift risk), and the live hook runs in-process, so a binary or WASM core needs a measured latency budget; the shield test corpus is the parity gate.

## Approval log

- 2026-11-26T21:12:47+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-11-27T01:00:14+0100 — column → dev. owner asked whether the core is published; phase 1 starts now
2026-11-27 03:13: e3f0db83e devitalizes the hooks/secret-shield lines trufflehog read as GitLab tokens (14 findings to 0 in that tree), so the vendored copies in the sanitizer and secrets-shield-core stop tripping their trufflehog gates after a re-sync. Core v0.1.0 (published before this) still carries the old lines; v0.1.1 must copy from e3f0db83e.

## Consumer contract 2026-11-27

Decided by main-agent@ai-maestro-janitor for the reports-sanitizer switch (answers sent to that session 2026-11-27): consumers vendor secrets-shield-core at a tag plus per-file sha256 (no submodule, no bun add: a marketplace install copies only the plugin tree); they keep the core/ and scan/ layout because scan/redact.ts, jsonl.ts, worker.ts and scan.ts import from ../core; a non-mod consumer drops register.ts and vendors all of core/ including known.ts (not imported at runtime, only by core tests); the caller sets SHIELD_SCAN_VERSION to its own plugin version, the core tag lives in UPSTREAM.json; the redact_bridge op protocol (no op, home, both, jsonl, all with passes) is stable across v0.1.x and a breaking change needs v0.2.0. Engine fixes land on Emasoft/secrets-shield-core, then a tag, then each consumer bumps its pin; until the janitor itself is repointed, a fix made first in the janitor is copied to the core and tagged.
