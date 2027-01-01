---
name: agentlens-diagnostics-integration
description: "should I switch a janitor detector to agentlensPro's window budget / does agentlensPro report account window utilization% / why is agentlensPro's window budget null / capacitySource none / how do I add an agentlensPro probe to a detector / where is the agentlens_probe integration / prefer agentlensPro over the home-grown token estimates / what does agentlensPro actually measure OTEL vs oauth usage / why is window-burn-rate detector split between enrich and cross-check / what does investigate_burn's cause or verdict field mean / FORK_STORM FAT_SESSION_REWRITES culprit attribution / does agentlensPro suppress the local token-usage-anomaly alarm / is the agentlensPro probe fail-open if the CLI binary is missing / heartbeat_burn_status_command heartbeat_investigate_burn_command config gate / two accounts show contradicting burn numbers 94% vs 5.9% / who is authoritative for window utilization percent / TTL-regime cadence probe shares the same integration shape"
ocd: 2026-07-12
lmd: 2026-12-27
metadata:
  node_type: memory
  type: project
  tier: component
  globs:
    - "scripts/lib/agentlens_probe.py"
    - "scripts/detectors/window-burn-rate.py"
    - "scripts/detectors/token-usage-anomaly.py"
publish-globally: false
---

# agentlensPro diagnostics integration

^UKOL3WE6 [desc:"the janitor's agentlensPro CLI integration lives in one shared substrate module used by two detectors plus the TTL probe", keywords:agentlens_probe_integration_shape shared_substrate_module config_gated_5s_bounded_fail_open which_detectors_use_agentlensPro where_is_agentlens_probe_py probe_json_parse_format_cause_clause, ocd:2026-07-12, lmd:2026-07-12]
The janitor consumes the optional machine-local **agentlensPro** CLI as a diagnostics
source through one shared substrate: **`scripts/lib/agentlens_probe.py`** (config-gated,
5 s-bounded, fail-open; `probe_json` → typed `parse_*` → `format_cause_clause`). Two
detectors use it, plus the TTL-regime cadence probe.

## The load-bearing verified fact (2026-07-12, live CLI)

^VICVILYL [desc:"agentlensPro measures spend via OTEL not oauth usage; window budget/percent/projection are null; authoritative only for burn rate and culprit attribution, never window utilization percent", keywords:does_agentlensPro_report_window_utilization_percent why_is_capacitySource_none agentlensPro_otel_vs_oauth_usage who_is_authoritative_for_window_percent get_burn_status_costPerHour_topSessions investigate_burn_findings_cause_shareOfWindow_confidence_verdict killed_the_switch_window_budget_to_agentlensPro_plan TRDD-90B47EM9_false_premise, ocd:2026-07-12, lmd:2026-07-12]
**agentlensPro observes spend via OTEL, NOT Anthropic's `/api/oauth/usage`.** With no
configured capacity it reports `capacitySource: "none"`, so its window **budget / % /
projection are null**. It is therefore authoritative ONLY for:

- realtime **burn RATE** — `get_burn_status.global.costPerHour`, `topSessions[]`
- **culprit / CAUSE** attribution — `investigate_burn.findings[{cause, shareOfWindow,
  confidence, verdict}]` (FORK_STORM, FAT_SESSION_REWRITES, …)

It is NOT authoritative for window **utilization%** — the OAuth rotator's
`/api/oauth/usage` read stays the only authoritative window% source. This killed the
naive "switch the window budget to agentlensPro" plan (TRDD-90B47EM9's original premise). [^1]

## The per-detector split (TRDD-WUUR2DFX; USER "Anomaly switch + burn enrich")

^M2D4155G [desc:"window-burn-rate uses agentlensPro only to enrich the culprit clause, keeping window-percent math authoritative; token-usage-anomaly keeps its local baseline primary, never suppressed", keywords:why_is_window_burn_rate_detector_split_between_enrich_and_cross_check does_agentlensPro_suppress_the_local_token_usage_anomaly_alarm window_burn_rate_enrich_vs_token_usage_anomaly_cross_check agentlens_cause_clause_vs_agentlens_enrich TRDD-WUUR2DFX_anomaly_switch_plus_burn_enrich local_alarm_never_downgraded_by_agentlensPro, ocd:2026-07-12, lmd:2026-07-12]
- **`window-burn-rate` → ENRICH.** Keeps the rotator's authoritative window% math
  (`token_burn`, unchanged); only the CULPRIT clause switches to `investigate_burn`
  (`_agentlens_cause_clause()`), native `token_history` fleet-scan as fallback.
- **`token-usage-anomaly` → CROSS-CHECK.** The local median+MAD baseline
  (`token_baseline.classify_recent`) stays PRIMARY and is **NEVER suppressed** —
  downgrading a real local signal on an account-level view would HIDE a real per-session
  spike. agentlensPro only CORROBORATES (burn rate) + ATTRIBUTES (cause) AFTER the local
  alarm (`_agentlens_enrich()`).

## The invariant every probe holds

^M5T1DZYI [desc:"every agentlensPro probe is config-gated, bounded, fail-open to native fallback, and prefer-when-present, so a machine without the CLI behaves identically — same shape as the TTL-regime probe", keywords:is_the_agentlensPro_probe_fail_open_if_the_cli_binary_is_missing heartbeat_burn_status_command_heartbeat_investigate_burn_command_config_gate TTL_regime_cadence_probe_shares_the_same_integration_shape do_not_invent_a_second_integration_shape machine_without_cli_is_byte_identical prefer_agentlensPro_over_home_grown_token_estimates_when_present, ocd:2026-07-12, lmd:2026-07-12]
Config-gated (`heartbeat_burn_status_command` / `heartbeat_investigate_burn_command` /
`heartbeat_account_status_command` — empty string disables), bounded (short timeout,
never a hot path — the expensive `investigate_burn` runs ONLY post-alarm/post-trip),
fail-open (missing binary / non-zero / timeout / bad JSON → native fallback, silent), and
prefer-when-present. So a machine WITHOUT the CLI is byte-identical to before. Same shape
as the TTL-regime probe in `heartbeat_cadence.py` (TRDD-0QQX9H0G) — do not invent a second
integration shape.

## Governed by

- [[janitor-architecture]] — the architecture hub (owns `scripts/**`).

## See also

- [[janitor-beat-tasks-and-limitations]] — the heartbeat's dynamic TTL-aware tiers
  that the agentlensPro TTL-regime probe is meant to inform.
- [[window-burn-rate-alarm-contract]] — the detector this enriches. On 2026-08-01
  its 94% and agentlensPro's 5.9% looked like a contradiction and were not: two
  correct readings of two DIFFERENT accounts (an idle alternate's 7d vs the live
  account's 5h). Before treating a disagreement here as either tool's defect,
  line up which account and which window each number describes.
- [[janitor-architecture-detectors-and-resilience]]

## Notes and lessons learned

[^1]: [id:ATOM-MG05-0016, status:valid, keywords:"verify_what_tool_measures_not_command_names probe_live_cli_before_designing capacity_source_none_false_premise", ocd:2026-07-12, lmd:2026-07-12] The GOLDEN-rule verification (probe the live CLI
  before writing parsers) caught the false premise BEFORE the wrong integration was built:
  two of the three TRDDs (90B47EM9, HL8H3XCV) were written assuming a "switch" — switch
  window-burn to `get_window_budget`, and suppress a token-anomaly alarm the account view
  contradicts. Both were invalidated by ONE live-CLI probe showing `capacitySource:none`.
  Lesson: verify what an external tool actually MEASURES against its live output, not its
  command names, before designing around it.
