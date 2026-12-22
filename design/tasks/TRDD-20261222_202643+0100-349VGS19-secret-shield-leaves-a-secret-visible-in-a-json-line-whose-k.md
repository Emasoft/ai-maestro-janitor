---
trdd-id: 349VGS19
title: Secret shield leaves a secret visible in a JSON line whose key ends in a name and an equals sign
column: todo
status: tasked
created: 2026-12-22T20:26:43+0100
updated: 2026-12-22T21:48:28+0100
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
approval-datetime: 2026-12-22T20:26:43+0100
severity: HIGH
---

# Secret shield leaves a secret visible in a JSON line whose key ends in a name and an equals sign

Found 2026-12-22 with made-up values, reading hooks/secret-shield/patterns.ts. A JSON line with a key such as "password=" (or ending in = and a blank, or a colon) and a secret-like value makes redactJsonLine throw 'redaction broke the JSON of a line'. Six of eight names tried fail; the same names after 'export ' do not. EFFECTS: (1) redactText and redactDeep catch the error in readJsonLines and keep the line as the plain rules left it, so a token or password behind an escaped newline in ANOTHER member of that line stays visible, although it is hidden when the key is absent; the value of the key itself stays visible too. (2) The bridge op jsonl ends with an error, so a whole transcript is refused (fail closed; no script calls that function today). (3) scripts/shield_scan counts the line as json-unredactable and skips redacting the file, so the finding is reported and the file keeps its secrets. The comment in readJsonLines says no known input reaches the catch; this input does. DO: hide each string of the line on its own when the whole-line walk fails, so one bad key cannot switch off the rest; keep the JSON valid; add these shapes as tests. The library session of secrets-shield-core has the shapes and may fix it in 0.5.0 (TRDD-RYFF7ZZR). DONE WHEN: every made-up line of this card comes back as valid JSON with its secrets hidden, and no pattern is loosened.

## Approval log

- 2026-12-22T20:26:43+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.

## Notes

2026-12-22 corrections: the trigger is the key AND a value the rules match (secret-like, a lone quote, a NAME=value pair, or text with a comma and brackets); a plain or empty value does not fail. More failing key endings: = with an opening single or double quote, and a colon with a blank and a single quote. Fourth effect: bridge op both (redact_texts) uses redactText, so it returns the text with the secret still visible instead of refusing it; it has no caller today. The scanner effect comes from reading the code; no scan was run. The library session reports a fix in its commit 7b27330 (its report, not checked here).
2026-12-22 second gap, same cause (the JSON walk reads a line only when the WHOLE line is JSON): with any text before the JSON on the line (a time, [INFO], a line number and a tab), a password=, a token: or a GitHub token behind an escaped newline stays visible through redactText. The same lines without the prefix are hidden. Tested with made-up values, 9 of 9 prefixed cases visible, 0 of 3 without a prefix. The library session says it finds each object or array on a line in its next candidate, but leaves password= and token: visible there until after 0.5.0.

## Acceptance checklist

- [ ] every failing shape of this card comes back as valid JSON with its secrets hidden, through redactJsonLine, redactText and the bridge ops jsonl and both
- [ ] the shapes are permanent tests, seen failing on the old code
- [ ] no pattern is loosened: the existing shield suite passes
- [ ] JSON with text before or after it on the line is read as JSON too, for password=, token: and provider keys behind an escape
