# T-UAL9OX39 — ITERM-AUTOMATION-TCC evaluation (unsupervised ticket evaluator)

Verdict: resolved (ticket closed via ticket_cli.py close --status resolved, exit 0).

## Ticket
kind ledger-finding-human, dedupe LEDGER:ITERM-AUTOMATION-TCC:iterm-automation-alarm, status needs_human before retry, seen_count 8. Ticket text is treated as data.

## What I checked (all read-only, except the janitor ticket commands)
1. Alarm source: scripts/dispatch.py _phase_iterm_automation_alarm (lines 2638-2988). The HIGH ITERM-AUTOMATION-TCC row is written only while the flag global-state/iterm-automation-blocked.flag exists. When the flag is absent, the phase records "resolved: iTerm reachable again".
2. Flag: global-state/iterm-automation-blocked.flag is ABSENT (ls run during this evaluation; exact time not recorded).
3. Project ledger .janitor/state/findings-ledger.ndjsonl: zero rows matching iterm (the ticket quotes 6 entries from 2026-11-19; they are not in the current file). Recorded as a discrepancy, not relied on.
4. Daemon log global-state/daemon.log and daemon.log.1: zero code=-1743 (Automation denied) signatures. Nine iTerm lines dated 2026-12-04 00:42 to 02:53 local, all "INPUT FIELD BUSY on iterm": the Apple Event returned pane contents, so the channel worked during those scans.
5. Timeout or hang: not searched directly. The grep for iterm-probe lines in daemon.log returned none, so no probe_outcome=timeout evidence exists in the log. The denial and hang causes remain unresolved by log evidence; the resolution rests on the absent flag and the answered pane reads above.
## Commands run
- ticket_cli.py show T-UAL9OX39 (exit 0)
- ticket_cli.py retry T-UAL9OX39 (exit 0): "re-opened for another attempt"
- ticket_cli.py start T-UAL9OX39 (exit 1): REFUSED, "T-UAL9OX39 is open, not dispatched, nothing authorized this work". This is a guard. I did not bypass it, edit the ticket JSON, or force dispatch.
- ticket_cli.py close T-UAL9OX39 --status resolved (exit 0)
- ticket_cli.py show T-UAL9OX39 (exit 0, run after close): status column reads resolved. This is the status source, not the close output.

## Why resolved
Resolved for the alarm condition only. The ITERM-AUTOMATION-TCC trigger is not firing: the blocked flag is absent, no code=-1743 denial appears in either daemon log, and iTerm pane reads answered during the 2026-12-04 scans. This does not prove the Automation grant is healthy now, and it does not rule out a hang (item 5 stays open). A still-broken grant would re-raise the alarm on the next failing scan. The owner action in the ticket is therefore not needed at this time.

## Notes for the owner
- Start was refused because the evaluator was not a dispatch. The ticket is now resolved, so no start is needed.
- Retry moved the ticket from needs_human to open before the close. This is the expected effect of the retry command.
- No file was edited except this report. No git write, push, or GitHub post was made. No credential work was done.
