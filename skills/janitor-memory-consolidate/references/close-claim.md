# Close the claim — keyed, fresh-shell-safe

`set-report` runs in the SAME Bash call that just wrote `$REPORT_FILE` (its vars are still
alive here). `complete` runs later with STATE_DIR RETYPED as the literal path from the spawn
prompt. Both name your claim id (`CLAIM_ID=<id>` from your claim step) and refuse without it
(janitor#385): the claim "in flight" may be another pass's.

The two commands (`set-report`, then `complete`) are in the report-closing step of this
chore's SKILL.md, where `${CLAUDE_PLUGIN_ROOT}` is already resolved to the absolute plugin
path. Run them exactly as written there. This file is read from disk, so a plugin-root
variable written here would stay literal (TRDD-JQLBZMMN).
