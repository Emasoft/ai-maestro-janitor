# Hand-cleared pending-agents manifest and the orphaned consolidate claim (2026-12-04)

Machine-state detail kept out of the PROJECT card TRDD-JM1U649N. Read by the main agent unless marked.

## pending-agents.json
- Filled by `scripts/hooks/on-subagent-start.py:108` (`pending_agents.add`), cleared by `scripts/hooks/on-subagent-stop.py:70` (`pending_agents.remove`, only when the payload carries an agent id). Constants `MAX_AGE_S` (7 d), `MAX_NUDGES` (3), `NUDGE_MIN_INTERVAL_S` (30 min) in `scripts/lib/pending_agents.py`; the eviction code using them was not read.
- A TaskStop kill fires no janitor hook. The designed path is `pending_agents.mark_stopped` (pending_agents.py:396): keeps the entry with `stopped: true`.
- At about 04:10 the main agent set the manifest to `[]` by hand after stopping the memory-consolidate subagent. Effect: the entry is gone instead of flagged; audit entry lost. The manifest was valid and hook-written again at 04:45.
- Findings ledger (project, 519 rows at about 04:51): one WORKER-STALLED row, ts 1796214580 (about 39 h before the clear). None after 04:07. Plugin-data ledger: 2 rows, none WORKER-STALLED. The 045800 stamp in the name of this note runs about 6 minutes ahead of the real clock.

## Orphaned consolidate claim
- `.janitor/state/memory-maint-claimed-1796353608-fb643e85.json`: consolidate, LOCAL, stamped 04:07, no done record.
- Its report `reports_dev/janitor-memory-subconscious-agent/20261204_040721+0100-consolidate-local.md` holds only the 3-line claim skeleton.
- No file under the LOCAL memory dir has an mtime after 04:00 (mtime test only; content not compared).
- Release: `claim_threshold_s` (scripts/memory_dispatch_claim.py:403-422) drops a header-only claim to the 6 h floor (`_STALE_CLAIM_FLOOR_S`), so the claim is eligible for expiry from about 10:07; `expire_stale_claims` (693-796) renames it to expired on the next orphaned-memory-maint run after that. `_find_completion_report` and `_reports_dir_candidates` read: writer and matcher use the same folder list, and exactly one report names the dispatch id. The installed 3.11.1 copy is byte-identical to the repo file (cmp).
- Correction: an earlier chat message named the `claimed-chore-stale` detector as the releaser. Wrong: that detector watches chores claimed by the ai-maestro server.
