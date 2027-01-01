# patterns.ts UBS critical triage (TRDD-Q6LPJTPO)

Source of the 17: reports_dev/ubs/20261104_054154+0100-js-secret-shield-taint-skipped.json (taint layer off, directory run of hooks/secret-shield, 33 criticals in total). Counting severity=critical with path hooks/secret-shield/patterns.ts gives 17: 3 constant-time-compare, 13 hardcoded-secrets, 1 loose-equality. This matches the "17 criticals" in 20261104_054154+0100-js-wedge.md line 65, which says they were never classified. No earlier file classifies them. 20261104_053912+0100-triage.md has no patterns.ts entry. The other 16 criticals of the 33 are outside patterns.ts (register.ts:39 plus 15 in tests/) and are not covered here; the wedge report classifies the 14 test-file ones as false positives. Line numbers re-checked against the current working tree (patterns.ts has no uncommitted diff); all 17 still point at the lines UBS quoted. No pattern text is reproduced here.

| finding | line | rule | verdict | reason |
|---|---|---|---|---|
| 1 | 78 | javascript.ctcompare.unsafe_secret_compare | FALSE POSITIVE | looksSecret compares the value with the same value after its redaction markers are stripped, to detect that a marker was present (a recursion guard). It is not a credential check against a stored secret, so there is no timing oracle; the redactor authenticates nothing. |
| 2 | 93 | javascript.ctcompare.unsafe_secret_compare | FALSE POSITIVE | The comparison is an integer test of the capture-group index against 0 (whole match vs. group). Flagged only because the local is named secret. |
| 3 | 96 | javascript.ctcompare.unsafe_secret_compare | FALSE POSITIVE | Same integer group-index test as line 93, selecting between the whole-match marker and a replace of the group text. |
| 4 | 143 | js.type-coercion.loose-equality | FALSE POSITIVE | The line is a code comment that mentions an equality expression. The real guard on the next line is a startsWith test for an equals sign; no loose-equality operator exists in code on this line. |
| 5 | 271 | js.security.hardcoded-secrets | FALSE POSITIVE | Entry in the LABELS table: kind id mapped to a human display name (private key). No credential value. |
| 6 | 273 | js.security.hardcoded-secrets | FALSE POSITIVE | LABELS entry, display name for the AWS secret key kind. |
| 7 | 274 | js.security.hardcoded-secrets | FALSE POSITIVE | LABELS entry, display name for the AWS session token kind. |
| 8 | 275 | js.security.hardcoded-secrets | FALSE POSITIVE | LABELS entry, display name for the GitHub token kind. |
| 9 | 278 | js.security.hardcoded-secrets | FALSE POSITIVE | LABELS entry, display name for the Slack token kind. |
| 10 | 281 | js.security.hardcoded-secrets | FALSE POSITIVE | LABELS entry, display name for the Google API key kind. |
| 11 | 283 | js.security.hardcoded-secrets | FALSE POSITIVE | LABELS entry, display name for the npm token kind. |
| 12 | 284 | js.security.hardcoded-secrets | FALSE POSITIVE | LABELS entry, display name for the PyPI token kind. |
| 13 | 285 | js.security.hardcoded-secrets | FALSE POSITIVE | LABELS entry, display name for the Hugging Face token kind. |
| 14 | 287 | js.security.hardcoded-secrets | FALSE POSITIVE | LABELS entry, display name for the bearer token kind. |
| 15 | 288 | js.security.hardcoded-secrets | FALSE POSITIVE | LABELS entry, display name for the URL password kind. |
| 16 | 293 | js.security.hardcoded-secrets | FALSE POSITIVE | PLURALS table entry (plural display name, URL passwords). |
| 17 | 294 | js.security.hardcoded-secrets | FALSE POSITIVE | PLURALS table entry (plural display name, bearer tokens). |

Totals: 17 findings = 0 REAL, 17 FALSE POSITIVE, 0 NEEDS RUNTIME CHECK. None blocks the patterns.ts split; no source change is warranted for these.

Reasoning for the hardcoded-secrets group: the matcher fires on string-literal key/value pairs whose key contains a token-like word. All 13 hits are the two label tables (LABELS lines 268-290 and PLURALS lines 292-296), whose values are English phrases for the redaction summary.

## Observation outside UBS output (latent, not demonstrated, not counted)

patterns.ts:96 replaces the capture-group text inside the match by string search, so it replaces the first occurrence of that text within the whole match. If a rule ever has a group whose text also occurs earlier in the match prefix, the prefix would be hidden and the secret left in view. Every rule in rules/*.ts requires a long group (20+ characters or a fixed prefix format), so I found no concrete input; a runtime check would be a bun test that feeds a header whose token text equals a word in its prefix, which I did not write. The replacement string is the internal marker, which contains no dollar sign, so replacement-pattern expansion is not an issue.
