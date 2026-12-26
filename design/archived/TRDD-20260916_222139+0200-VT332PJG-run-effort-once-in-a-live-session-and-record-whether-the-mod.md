---
trdd-id: VT332PJG
title: Run /effort once in a live session and record whether the model-switch stamp advanced
column: superseded
created: 2026-09-16T22:21:39+0200
updated: 2026-12-26T05:46:33+0100
current-owner: session
created-by: session
task-type: spike
min-approval-requirement: none
assignee: owner
mandate: true
mandated-by: user
approved: true
approval-judge: session
approval-datetime: 2026-09-16T22:21:39+0200
parent-trdd: GK35MOXU
status: archived
superseded-by: [5AFVXQKS]
---

# Run /effort once in a live session and record whether the model-switch stamp advanced

Owner keystroke wanted by TRDD-GK35MOXU box 3: in any live Claude Code session on this machine run /effort once (change the effort level, then change it back), then compare .janitor/state/model-switch-acked.ts (an integer generation) and the tail of .janitor/logs/external-clear.log before and after. Record here: did a new 'model switch acked (gen N)' line appear? Yes ⇒ PostModelSwitch fires on an effort-only change and the fallback poll (prefix_invalidated) can be retired; No ⇒ it does not, keep the poll. Either answer closes this card; GK35MOXU is blocked on it.

## Approval log

- 2026-09-16T22:21:39+0200 — MANDATE issued by session (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
PARKED by the owner 2026-09-27 (verbatim: 'we are currently using a gateway with gomodel that does not allow to change effort. we will do it when we will be back to use the anthropic server.'): the /effort live observation waits until the account is back on the Anthropic server; the card stays human_review and keeps blocking GK35MOXU until then.
- 2026-12-26T05:46:33+0100 — SUPERSEDED by main-agent@ai-maestro-janitor. The /effort test only decided whether to retire a fallback poll of the external clear, and that whole trigger was removed. GK35MOXU, which is blocked on this card, is moot for the same reason. Verdict of the board review of 2026-12-26, confirmed by a second agent against v3.13.4..
