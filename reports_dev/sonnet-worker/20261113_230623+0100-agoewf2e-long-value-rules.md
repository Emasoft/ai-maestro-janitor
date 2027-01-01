# AGOEWF2E Done-when 3 - secret-shield rules vs values over 64 KB

## Result
- 2 of 58 measured cases MISS silently (0 matches, no error, redact() leaves text unchanged), both group loops: `privateKey` header loop `(?:[A-Z0-9]+ )*` and jsonPair `JSON_PLAIN` escape loop `(?:\\.[^"\\\r\n]*)*`.
- Every other measured rule/regex: matched in full and hidden at all 6 sizes (64K, 256K, 512K, 1M, 2M, 4M), regex alone and redact().
- Misses are iteration-count ceilings, not size: JSON_PLAIN first miss at 589,823 loop iterations in 3 densities (2, 3, 64 chars per iteration -> 1,179,646 / 1,769,469 / 37,748,672 chars); privateKey header first miss at 1,474,557 tokens (2-char unit 2,949,114 chars; 4-char unit 5,898,240 chars, unit-length independent).
- Both are adversarial shapes (a 1.4M-token PEM header; 590K backslash escapes inside one JSON string value). Realistic long values (key bodies, base64, sparse `\n` every 64 chars up to 4 MB) are hidden.

## Method
- `claude plugin test` (plugin engine; bun=none, no process global). Scratch copy only: git archive HEAD (2637e7f7) hooks/secret-shield, plugin.json copied, hooks.json {"modules":["./secret-shield/register.ts"]}; scratch patterns.ts got one appended export `__priv` (private regexes + helper fns). Repo untouched.
- One valid value per size (65536, 262144, 524288, 1048576, 2097152, 4194304 chars of the variable part), mixed alphabet (never x runs), alone in its text. Per size: regex alone (fresh RegExp, matchAll; `F` = match covers whole value) and redact() (hidden = output < 4096 chars). Values built at runtime; no token text printed. Warm-up at 4096 first.
- Bisect: exact (step 1 iteration) binary search on the group-loop iteration count; redact() checked at last-ok / first-miss / 2x first-miss.
- Load (uptime 1m/5m, start -> end): meas run (table below, run5) 10.3/52.7 -> 10.2/52.0; first meas run (same results) 97.5/92.4 -> 83.4/89.6; bisect scan 38.5/75.6 -> 20.8/65.1; exact bisect 13.4/57.0 -> 12.4/55.3. Host load was high (up to 156) in the first runs; misses are deterministic (same two misses at load ~100 and ~10); timings are secondary.

## Inventory (hooks/secret-shield)
Exports measured (class-only loops, no group loop; all can exceed 64 KB): anthropicKey, openaiProjectKey, huggingfaceToken, awsSessionToken, googleOAuthClientSecret, digitaloceanPat/OAuthToken/RefreshToken, pypiToken, slackToken, slackWebhook (3 segments), slackAppToken (3 segments), stripeSecretKey, stripeWebhookSecret, bearerToken, jwt (seg1, seg3), gitlab x13 prefixed tokens (optional TAIL group is `?`, not a loop), gitlabSessionCookie, gitlabSessionCookieValueFirst, CONN, JSON_ESCAPED, line-assignment regex (unquoted, quoted, strong-name `{40,}` base64 branch).
Group loop (yes): privateKey header (`(?:[A-Z0-9]+ )*`; the body `[\s\S]*?` is a class loop, measured separately: no miss), JSON_PLAIN (`(?:\\.[^"\\\r\n]*)*`), URL_PASSWORD (control: unrolled + URL_PASSWORD_BOUND 4096, hidden at all sizes), helper regexes in looksSecret/propagates (dotted-identifier `(\.[A-Za-z_]...)+`, `[a-z]+([-_./][a-z]+)+`, host-like `(\.[A-Za-z0-9-]+)+`): no miss up to 4 MB / 1.4M iterations (a miss there would over-hide, not leak).
Skipped, cannot match >64 KB (read from source): openaiLegacyKey (fixed 20+8+20), openaiKey48 (48), awsAccessKey (16), awsSecretKeyAssignment (40; lookahead refuses a longer run by design), awsSecretKeyJson (40), googleApiKey (35), googleOAuthAccessToken (bounded 2048 + 4x512), googleOAuthRefreshToken (bounded 512), githubTokenClassic/FineGrained (bounded 255), npmToken (36), sendgridKey (22+43), slackConfigAccessToken (163-166), slackConfigRefreshToken (146), SESSION_VALUE + redactGitlabSessionWindows (windows capped at SESSION_WINDOW 512, value 32 hex + 40 prefix), MARK/MARKS/MARK_SPLIT (fixed marker), SECRET_NAME/NOT_SECRET_NAME/STRONG_NAME (run on a variable name, not a value).
Also measured (class-only, not rules): PLACEHOLDER (x-run, `$(..)`, `your..`), isSecretFile (`.env.`, `service-account..json`, `..pem`): all correct at 4 MB.

## Bisect (plugin engine)
| regex | group loop | first missed | iterations | chars | redact() at first miss |
|---|---|---|---|---|---|
| JSON_PLAIN, 2 chars/iter | `(?:\\.[^"\\\r\n]*)*` | 1,179,646 | 589,823 | 1,179,646 | value visible (hits 0) |
| JSON_PLAIN, 3 chars/iter | same | 1,769,469 | 589,823 | 1,769,469 | visible |
| JSON_PLAIN, 64 chars/iter (sparse) | same | 37,748,672 | 589,823 | 37,748,672 | visible |
| privateKey header, 2-char token | `(?:[A-Z0-9]+ )*` | 2,949,114 | 1,474,557 | 2,949,114 | visible (whole key) |
| privateKey header, 4-char token | same | 5,898,240 (1024-step) | 1,474,560 | 5,898,240 | not run |
Last ok is 1 iteration lower; redact() hid at last ok and at every size below. Above first miss every probed size missed (64K-step scan to 4M for esc/2 and esc/3, listing read to about 3.4M; privateKey: 4M probe only). Slow-mode step (about 26-77x for a 4x size step, then linear) seen before the miss: privateKey header 64K->256K 0.2->5.6 ms; JSON_PLAIN esc/3 64K->256K 0.0->6.0 ms; helper dotted regexes 256K->512K 0.2->6.2 ms.

## Caveats
- jsonPlain[esc/3] redact() shows VISIBLE at 512K in the table below: artifact, not size. 524,288 is not a multiple of 3, the value ends in a lone backslash, the string runs unterminated to `}` and looksSecret rejects it (same at 128K, 320K, 704K...; in the 64K-step scan every size with n mod 3 = 2). A separate, tiny gap (JSON string value ending in a backslash before the closing quote), unrelated to size; not investigated.
- Not measured: a long value inside other text (only alone in its text); sizes above 4 MB except the bisects; other alphabets; redact() at privateKey 4-char first miss. First-miss counts have +-1 off-by-one depending on how the loop counts the last iteration.
- Mechanism inferred (JavaScriptCore iteration ceiling on group loops), not read from engine source. System Bun / Node not run.
- Fix direction (not done): unroll or bound the two loops with a fail-closed guard like URL_PASSWORD_BOUND, bound at well under 589,823 iterations / 1,474,557 tokens.

## Table (run5, load 10.3/52.7; cells: a=count of regex-alone matches, PART = no match; r=kind-hits/H hidden or VISIBLE; ms alone|redact; helper rows: ok = expected result, ms)
Sizes in cell order: 64K | 256K | 512K | 1M | 2M | 4M. 'group-loop' = unbounded quantifier over a group.

| rule | can exceed 64 KB | group-loop | 64K | 256K | 512K | 1M | 2M | 4M |
|---|---|---|---|---|---|---|---|---|
| anthropicKey | yes | no | a1 r1/H 0.0|0.4 | a1 r1/H 0.1|1.3 | a1 r1/H 0.2|2.6 | a1 r1/H 0.4|5.4 | a1 r1/H 0.7|13.1 | a1 r1/H 1.5|19.5 |
| openaiProjectKey | yes | no | a1 r1/H 0.0|0.3 | a1 r1/H 0.1|1.0 | a1 r1/H 0.2|2.5 | a1 r1/H 0.3|4.5 | a1 r1/H 0.7|10.2 | a1 r1/H 1.5|20.1 |
| huggingfaceToken | yes | no | a1 r1/H 0.0|0.7 | a1 r1/H 0.1|2.7 | a1 r1/H 0.2|4.8 | a1 r1/H 0.3|10.8 | a1 r1/H 0.6|21.0 | a1 r1/H 1.2|42.1 |
| awsSessionToken | yes | no | a1 r1/H 0.0|0.3 | a1 r1/H 0.1|0.9 | a1 r1/H 0.2|1.9 | a1 r1/H 0.3|3.4 | a1 r1/H 0.7|6.8 | a1 r1/H 1.4|14.8 |
| googleOAuthClientSecret | yes | no | a1 r1/H 0.0|0.2 | a1 r1/H 0.1|0.5 | a1 r1/H 0.2|0.9 | a1 r1/H 0.3|1.9 | a1 r1/H 0.7|3.6 | a1 r1/H 1.3|7.3 |
| digitaloceanPat | yes | no | a1 r1/H 0.0|0.5 | a1 r1/H 0.1|1.8 | a1 r1/H 0.3|3.8 | a1 r1/H 0.5|7.2 | a1 r1/H 1.1|14.5 | a1 r1/H 2.2|28.6 |
| digitaloceanOAuthToken | yes | no | a1 r1/H 0.0|0.5 | a1 r1/H 0.1|2.7 | a1 r1/H 0.3|3.7 | a1 r1/H 0.6|7.6 | a1 r1/H 1.3|15.2 | a1 r1/H 2.5|31.1 |
| digitaloceanRefreshToken | yes | no | a1 r1/H 0.0|0.5 | a1 r1/H 0.1|1.8 | a1 r1/H 0.3|3.7 | a1 r1/H 0.6|7.4 | a1 r1/H 1.1|14.6 | a1 r1/H 2.1|31.8 |
| pypiToken | yes | no | a1 r1/H 0.0|0.4 | a1 r1/H 0.1|1.3 | a1 r1/H 0.2|2.7 | a1 r1/H 0.3|5.8 | a1 r1/H 0.8|15.1 | a1 r1/H 1.5|27.5 |
| slackToken | yes | no | a1 r1/H 0.0|0.7 | a1 r1/H 0.1|3.0 | a1 r1/H 0.2|4.4 | a1 r1/H 0.3|9.3 | a1 r1/H 0.6|18.4 | a1 r1/H 1.6|40.8 |
| stripeSecretKey | yes | no | a1 r1/H 0.0|0.6 | a1 r1/H 0.1|2.5 | a1 r1/H 0.2|4.6 | a1 r1/H 0.3|9.2 | a1 r1/H 1.8|19.4 | a1 r1/H 1.3|36.0 |
| stripeWebhookSecret | yes | no | a1 r1/H 0.0|0.6 | a1 r1/H 0.1|3.1 | a1 r1/H 0.2|4.6 | a1 r1/H 0.3|9.1 | a1 r1/H 0.7|19.1 | a1 r1/H 1.3|36.9 |
| bearerToken | yes | no | a1 r1/H 0.0|0.4 | a1 r1/H 0.1|1.4 | a1 r1/H 0.2|2.9 | a1 r1/H 0.4|6.5 | a1 r1/H 0.6|12.1 | a1 r1/H 2.0|22.9 |
| jwt[seg1] | yes | no | a1 r1/H 0.0|0.3 | a1 r1/H 0.1|1.1 | a1 r1/H 0.2|2.2 | a1 r1/H 0.3|5.1 | a1 r1/H 0.7|8.9 | a1 r1/H 1.4|20.3 |
| jwt[seg3] | yes | no | a1 r1/H 0.0|0.3 | a1 r1/H 0.1|1.1 | a1 r1/H 0.2|2.1 | a1 r1/H 0.3|4.3 | a1 r1/H 0.6|10.0 | a1 r1/H 1.3|20.6 |
| slackWebhook[T] | yes | no | a1 r1/H 0.0|0.3 | a1 r1/H 0.1|1.9 | a1 r1/H 0.3|1.9 | a1 r1/H 0.5|4.1 | a1 r1/H 1.1|8.4 | a1 r1/H 2.3|17.4 |
| slackWebhook[B] | yes | no | a1 r1/H 0.0|0.3 | a1 r1/H 0.1|1.0 | a1 r1/H 0.3|2.3 | a1 r1/H 0.5|4.1 | a1 r1/H 1.1|9.1 | a1 r1/H 2.2|17.2 |
| slackWebhook[tail] | yes | no | a1 r1/H 0.0|0.2 | a1 r1/H 0.1|0.6 | a1 r1/H 0.2|1.2 | a1 r1/H 0.3|3.0 | a1 r1/H 0.6|4.7 | a1 r1/H 1.2|11.8 |
| slackAppToken[A] | yes | no | a1 r1/H 0.0|0.7 | a1 r1/H 0.1|2.8 | a1 r1/H 0.2|5.9 | a1 r1/H 0.4|8.9 | a1 r1/H 0.7|17.7 | a1 r1/H 2.1|39.2 |
| slackAppToken[digits] | yes | no | a1 r1/H 0.0|0.6 | a1 r1/H 0.1|2.2 | a1 r1/H 0.2|4.4 | a1 r1/H 0.3|8.4 | a1 r1/H 0.6|17.5 | a1 r1/H 1.4|39.5 |
| slackAppToken[tail] | yes | no | a1 r1/H 0.0|0.8 | a1 r1/H 0.1|2.8 | a1 r1/H 0.2|5.6 | a1 r1/H 0.3|10.3 | a1 r1/H 0.7|20.7 | a1 r1/H 1.3|50.4 |
| privateKey[body] | yes | no | a1 r1/H 0.1|0.2 | a1 r1/H 0.3|0.8 | a1 r1/H 0.5|1.4 | a1 r1/H 1.1|2.8 | a1 r1/H 2.2|5.5 | a1 r1/H 4.5|11.1 |
| privateKey[noend] | yes | no | a1 r1/H 0.1|0.2 | a1 r1/H 0.3|0.8 | a1 r1/H 0.6|1.4 | a1 r1/H 1.2|2.8 | a1 r1/H 2.3|5.6 | a1 r1/H 5.0|13.4 |
| privateKey[header] | yes | YES (?:[A-Z0-9]+ )* | a1 r1/H 0.2|0.5 | a1 r1/H 5.6|6.9 | a1 r1/H 10.3|12.5 | a1 r1/H 21.2|28.4 | a1 r1/H 41.7|54.6 | a0 PART r0/VISIBLE 56.9|117.0 |
| gitlabPat | yes | no | a1 r1/H 0.0|0.3 | a1 r1/H 0.1|0.7 | a1 r1/H 0.2|1.3 | a1 r1/H 0.4|2.5 | a1 r1/H 0.7|6.9 | a1 r1/H 1.3|11.8 |
| gitlabOAuthAppSecret | yes | no | a1 r1/H 0.0|0.2 | a1 r1/H 0.1|0.8 | a1 r1/H 0.2|1.3 | a1 r1/H 0.3|3.2 | a1 r1/H 0.6|8.2 | a1 r1/H 1.2|13.7 |
| gitlabDeployToken | yes | no | a1 r1/H 0.0|0.2 | a1 r1/H 0.1|0.7 | a1 r1/H 0.2|2.0 | a1 r1/H 0.3|3.1 | a1 r1/H 1.3|5.6 | a1 r1/H 1.2|14.1 |
| gitlabRunnerToken | yes | no | a1 r1/H 0.0|0.2 | a1 r1/H 0.1|0.8 | a1 r1/H 0.2|2.2 | a1 r1/H 0.3|2.7 | a1 r1/H 0.7|6.3 | a1 r1/H 1.2|13.5 |
| gitlabRunnerRegistrationToken | yes | no | a1 r1/H 0.0|0.2 | a1 r1/H 0.1|0.7 | a1 r1/H 0.2|2.2 | a1 r1/H 0.3|2.6 | a1 r1/H 0.6|6.4 | a1 r1/H 1.3|14.0 |
| gitlabCicdJobToken | yes | no | a1 r1/H 0.0|0.2 | a1 r1/H 0.1|0.7 | a1 r1/H 0.2|2.2 | a1 r1/H 0.3|2.9 | a1 r1/H 0.6|5.9 | a1 r1/H 1.3|14.8 |
| gitlabTriggerToken | yes | no | a1 r1/H 0.0|0.2 | a1 r1/H 0.1|0.7 | a1 r1/H 0.2|1.3 | a1 r1/H 0.3|3.2 | a1 r1/H 0.6|8.9 | a1 r1/H 1.3|16.0 |
| gitlabFeedToken | yes | no | a1 r1/H 0.0|0.2 | a1 r1/H 0.1|0.7 | a1 r1/H 0.2|1.4 | a1 r1/H 0.3|6.7 | a1 r1/H 0.6|9.1 | a1 r1/H 1.2|16.0 |
| gitlabIncomingMailToken | yes | no | a1 r1/H 0.0|0.2 | a1 r1/H 0.1|0.7 | a1 r1/H 0.2|2.2 | a1 r1/H 0.3|3.5 | a1 r1/H 0.7|6.5 | a1 r1/H 2.0|17.7 |
| gitlabAgentToken | yes | no | a1 r1/H 0.0|0.2 | a1 r1/H 0.1|0.8 | a1 r1/H 0.2|2.2 | a1 r1/H 0.3|3.6 | a1 r1/H 0.7|6.1 | a1 r1/H 1.4|17.6 |
| gitlabWorkspaceToken | yes | no | a1 r1/H 0.0|0.2 | a1 r1/H 0.1|0.8 | a1 r1/H 0.2|1.5 | a1 r1/H 1.0|3.5 | a1 r1/H 0.6|6.7 | a1 r1/H 1.3|17.0 |
| gitlabScimToken | yes | no | a1 r1/H 0.0|0.2 | a1 r1/H 0.1|1.5 | a1 r1/H 0.2|1.5 | a1 r1/H 0.3|6.1 | a1 r1/H 0.6|10.4 | a1 r1/H 1.9|15.6 |
| gitlabFeatureFlagClientToken | yes | no | a1 r1/H 0.0|0.2 | a1 r1/H 0.1|0.8 | a1 r1/H 0.2|2.3 | a1 r1/H 0.3|3.6 | a1 r1/H 0.6|9.7 | a1 r1/H 1.2|16.0 |
| gitlabSessionCookie | yes | no | a1 r1/H 0.0|1.5 | a1 r1/H 0.1|3.3 | a1 r1/H 0.2|7.2 | a1 r1/H 0.3|14.0 | a1 r1/H 0.6|31.9 | a1 r1/H 1.3|60.1 |
| gitlabSessionCookieValueFirst | yes | no | a1 r1/H 0.0|1.1 | a1 r1/H 0.1|4.4 | a1 r1/H 0.2|6.9 | a1 r1/H 0.4|14.5 | a1 r1/H 0.7|30.7 | a1 r1/H 1.4|60.0 |
| URL_PASSWORD(control) | yes | YES (fixed, bound 4096) | a1 r1/H 0.0|1.1 | a1 r1/H 0.1|3.8 | a1 r1/H 0.2|11.7 | a1 r1/H 0.3|16.4 | a1 r1/H 0.7|38.8 | a1 r1/H 1.4|73.4 |
| assign[unquoted] | yes | no | a1 r1/H 1.2|1.6 | a1 r1/H 4.6|7.2 | a1 r1/H 10.1|14.3 | a1 r1/H 18.8|23.5 | a1 r1/H 37.8|48.9 | a1 r1/H 72.2|101.2 |
| assign[quoted] | yes | no | a1 r1/H 0.7|1.0 | a1 r1/H 3.1|5.2 | a1 r1/H 5.9|9.3 | a1 r1/H 11.7|19.0 | a1 r1/H 24.8|34.4 | a1 r1/H 46.6|75.3 |
| assign[strongname] | yes | no | a1 r1/H 0.2|0.6 | a1 r1/H 0.9|2.0 | a1 r1/H 1.8|5.6 | a1 r1/H 4.1|9.1 | a1 r1/H 7.5|20.6 | a1 r1/H 14.8|43.4 |
| jsonPlain[noescape] | yes | YES (?:\\.[^"\\\r\n]*)* (0 iter) | a1 r1/H 0.0|1.2 | a1 r1/H 0.1|4.5 | a1 r1/H 0.2|8.8 | a1 r1/H 1.0|15.9 | a1 r1/H 0.6|36.0 | a1 r1/H 1.2|71.5 |
| jsonPlain[esc/64] | yes | YES | a1 r1/H 0.0|0.4 | a1 r1/H 0.1|5.0 | a1 r1/H 0.2|3.4 | a1 r1/H 0.3|7.0 | a1 r1/H 0.7|15.5 | a1 r1/H 11.4|41.7 |
| jsonPlain[esc/3] | yes | YES | a1 r1/H 0.0|0.5 | a1 r1/H 6.0|8.9 | a1 r0/VISIBLE 12.6|18.1 | a1 r1/H 24.5|33.2 | a0 PART r0/VISIBLE 39.7|55.0 | a0 PART r0/VISIBLE 43.3|72.5 |
| jsonEscaped | yes | no | a1 r1/H 0.0|1.1 | a1 r1/H 0.1|4.9 | a1 r1/H 0.2|8.7 | a1 r1/H 0.4|15.7 | a1 r1/H 0.6|36.3 | a1 r1/H 1.3|70.8 |
| CONN[Password] | yes | no | a1 r1/H 0.0|1.5 | a1 r1/H 0.1|5.9 | a1 r1/H 0.2|12.7 | a1 r1/H 0.3|24.1 | a1 r1/H 0.6|49.6 | a1 r1/H 2.0|95.7 |
| helper:looksSecret dotted-ident | yes | YES | ok 0.1 | ok 0.2 | ok 6.2 | ok 12.1 | ok 24.3 | ok 54.1 |
| helper:propagates dotted-ident | yes | YES | ok 0.1 | ok 0.3 | ok 5.3 | ok 10.4 | ok 22.4 | ok 42.5 |
| helper:propagates lower-hyphen | yes | YES | ok 0.1 | ok 0.3 | ok 7.3 | ok 14.2 | ok 29.2 | ok 57.6 |
| helper:propagates host-like | yes | YES | ok 0.1 | ok 0.4 | ok 0.9 | ok 8.3 | ok 17.7 | ok 37.6 |
| helper:PLACEHOLDER x-run | yes | no | ok 0.0 | ok 0.1 | ok 0.1 | ok 0.3 | ok 0.6 | ok 1.2 |
| helper:PLACEHOLDER dollar-paren | yes | no | ok 0.0 | ok 0.1 | ok 0.2 | ok 0.4 | ok 0.8 | ok 1.7 |
| helper:PLACEHOLDER your-run | yes | no | ok 0.0 | ok 0.1 | ok 0.2 | ok 0.3 | ok 0.7 | ok 2.2 |
| isSecretFile .env.X | yes | no | ok 1.6 | ok 6.2 | ok 12.3 | ok 36.5 | ok 58.0 | ok 100.1 |
| isSecretFile service-account | yes | no | ok 1.5 | ok 6.6 | ok 12.2 | ok 24.6 | ok 50.0 | ok 100.4 |
| isSecretFile X.pem | yes | no | ok 1.5 | ok 6.1 | ok 13.0 | ok 24.5 | ok 49.0 | ok 98.5 |
