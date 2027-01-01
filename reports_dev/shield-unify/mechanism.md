# Redacting secrets before the model reads them: hooks vs mods (Claude Code 2.1.352)

Verdict: a mod reaches more than a command hook, not everything. `session.append` rewrites, before storage and sending, the text blocks and tool_result `content` of every row (TYPES:16879-16882); it can not change thinking, tool_use or media blocks (section 5). Error tool results: rewritable there in the types, PROBED only for a Bash error on 2.1.318, INFERRED for 2.1.352 and other errors. Command hooks replace only SUCCESSFUL tool results (PostToolUse `updatedToolOutput`); elsewhere they can only block or add context. Failure: a mod hook fails open unless its `.catch` answers; a command hook with `onFailure: "block"` fails closed only by refusing (prompt, pre-tool call), and on PostToolUse it can not withhold a result that already exists. A mod unloaded after a crash leaves everything unredacted for the rest of the session. jr-redact 0.1.0 (enabled, user scope) returns error results unredacted: confirmed by reading.

Markers: DOC = local copy of the Claude Code chapter (file:line). TYPES = generated declarations, header "Written by Claude Code 2.1.352" (file:line). PROBED = the project earlier live probe as cited in its code comment, not re-run. INFERRED = reading only, untested. Nothing was run live in this task.

Sources:
- HOOKS = ~/.claude/plugins/cache/emasoft-plugins/mods-expert-developer-plugin/1.0.1/skills/mods-doc-hooks-reference/references/chapter.md
- MODREF = same plugin, skills/mods-doc-mods-reference/references/chapter.md (doc says "as of v2.1.290")
- EVENTS = same plugin, skills/mods-doc-mods-and-events/references/chapter.md
- TOOLS = same plugin, skills/mods-doc-native-toolset-reference/references/chapter.md
- TYPES = ~/Code/Overseer/worker-plugin/.claude-plugin/types/claude-code/index.d.ts

## 1. Coordinator lead: jr-redact 0.1.0 (VERIFIED by reading)

- `claude plugin list`: `jr-redact at claude-code-mods`, Version 0.1.0, Scope user, enabled.
- ~/.claude/plugins/cache/claude-code-mods/jr-redact/0.1.0/hooks/hooks.json = `{ "modules": ["./register.ts"] }`. One hook only: `tool.call`. No `.catch`. No other event.
- hooks/register.ts:11 `if (ran.deny !== undefined || ran.isError) return ran` -> every error result reaches the model raw: Bash non-zero exit (all but grep, rg, egrep, fgrep, find, diff, test, `[`, git diff, git grep exit 1, TOOLS:202), a tool that threw or was interrupted, an MCP error.
- hooks/register.ts:16 returns `{ result, context: ran.context }`: `context` (settings hooks additionalContext riding the call, TYPES:20928-20934) passes raw; `ref`, `text`, `isReadOnly` dropped (core re-validates and remaps, TYPES:20903-20905, 20941).
- No `.catch`: a throw or 10 s overrun in `redactValue` after `next` -> "its last next result stands" = raw result (TYPES:5835-5839, EVENTS:322-333).
- Reaches no other content: prompts, attachments, deliveries, hook context, agent reports.

## 2. Command hooks

PostToolUse fields (HOOKS:2181-2188):
| field | effect |
| :- | :- |
| `updatedToolOutput` | replaces the result before Claude sees it; must match the tool output shape (Bash `{stdout, stderr, interrupted, isImage}`); for a built-in tool a mismatched value is ignored and the original used (HOOKS:2207-2211) |
| `updatedMCPToolOutput` | MCP only, no schema validation |
| `decision: "block"` + `reason` | adds the reason; Claude still sees the original output (HOOKS:2183) |
| `additionalContext` | adds a reminder; 10,000-char cap, over it a file path + 2,000-char preview (HOOKS:1014-1018) |

Other rewrite points (HOOKS:1136-1143): PreToolUse `updatedInput`, PermissionRequest `updatedInput`, PostToolUse `updatedToolOutput`. "UserPromptSubmit: can not replace the prompt" (HOOKS:1141). PostToolUseFailure: `additionalContext` only (HOOKS:2289-2295). MessageDisplay `displayContent`: screen only, Claude keeps the original (HOOKS:1576-1578).

Failure: a timeout cancels the hook and discards its output (HOOKS:890-897). `onFailure: "block"` (v2.1.295+, command and http hooks, not async ones) makes a failure do what exit 2 does on that event (HOOKS:942): on UserPromptSubmit and PreToolUse it blocks the prompt or the call (fail-closed by refusal); on PostToolUse exit 2 = "Shows stderr to Claude; the tool already ran" (HOOKS:966), so the original result is still delivered (INFERRED: nothing in the docs withholds it). So PostToolUse redaction fails open on crash, timeout, bad JSON or wrong shape, with or without `onFailure`. Matching hooks run in parallel (HOOKS:430); a second hook rewrite replaces the first (HOOKS:2238), order undefined (INFERRED).

## 3. Mod events that rewrite model-bound content (TYPES, 2.1.352)

| event | rewrite | notes |
| :- | :- | :- |
| `tool.call` | `ran = await next(e)`, return `{ result }` or `{ deny }` | hook result validated against the output schema, remapped (TYPES:20903-20905); `deny` after `next` withholds: model reads `<tool> ran, and a plugin withheld its result: <text>` (TYPES:20885-20888); the error shape `{ isError, result, text }` is core-only (TYPES:20964-20973); any tool.call hook matching a tool turns off its WebFetch/WebSearch background move and live output (TYPES:5929-5933) |
| `tool.run` | `{ result, context?, content? }`; `content` max 100 text/image blocks, 15 images, 50,000 chars beside one | result read before any PostToolUse (TYPES:7057-7060); PostToolUse sees its answer (TYPES:5919) |
| `session.append` | `next({ ...e, message })`: text blocks, tool_result `content` and `is_error` (TYPES:16879-16882) | "stored and sent after"; screen, SDK stream, Remote Control may show the row first, model and transcript never (TYPES:6810-6812); rewrite cuts the stored structured record to ids, paths, names, kinds, counts (TYPES:16801-16802); answering without `next` is skipped (TYPES:16923-16925); `agentId` on subagent rows (TYPES:16830-16836); doors (TYPES:16795): prompt, command, response, tool-result, tool-message, delivery, attachment, hook-context, note, compaction, notice, queue |
| `prompt.attachment` | `{ text }` or `{ text: null }` | engine-injected rows (TYPES:6286-6301): reminders, mentioned files, settings-hook output (origin kind `hook` + event, TYPES:13044), plugin context, a notification delivered into a running turn (TYPES:13036) |
| `prompt.submit` | `next({ ...e, text })` or `{ drop }` | rewrite not applied when `command` is set: mask at `command.run` / `skill.prompt` (TYPES:14264-14281); `isMeta`: "Delivered into a running turn it takes a rewrite; starting a turn, none" (TYPES:14286) |
| `prompt.mention` | `{ deny }`, another `path`, added `context` | no `tool.call` for an @-mention read (TYPES:6302-6315) |
| `prompt.context`, `prompt.compose`, `prompt.section` | first-message blocks (CLAUDE.md), system prompt | TYPES:6260-6276; MODREF "Prompts and what Claude reads" |
| `skill.prompt` | `{ text }` | TYPES:6457-6467 |
| `agent.report` | `{ text }` or `{ consumed }` | each fg/bg run that ends or stops; not for workflow `agent()`, teammates (use `session.receive`), remote agents, observers, hooks-off runs (TYPES:6146-6175). In TYPES only, absent from MODREF |
| `session.receive` / `session.send` | `next({ ...e, text })`, `{ consumed }` / `{ isDelivered: false }` | inbound peer, relay, Remote Control, task-notification deliveries before queueing (TYPES:6795-6805); outbound SendMessage (TYPES:6822-6833) |
| `session.compact` | rewrite or skip compaction | MODREF Session table |

Failure, every event: a hook that throws, overruns its budget or answers a wrong shape is skipped; before `next` the chain below runs in its place, after `next` its last result stands (TYPES:5835-5839, EVENTS:322-333). Fail closed only with a `.catch` on the same statement (TYPES:14584-14598). Budget: own time 10 s (40 s without JIT), clock stopped during `next` and `$` calls; `.catch` grace 1 s (15 s without JIT) (TYPES:7888-7932); `$.process.run` 30 s default, 10 min max (MODREF Limits). A mod that crashes or blocks the shared hooks worker is unloaded; three untraceable crashes unload every non-built-in mod (mods-overview additional notes section 6) -> silent fail-open for the rest of the session.

## 4. Per content type

1. Built-in tool success (Bash, Read, Grep, Glob, WebFetch)
   - Hook: PostToolUse `updatedToolOutput`. REPLACE, exact per-tool shape. Fail-open (timeout, crash, mismatch -> original). Default timeout 600 s (HOOKS:1451).
   - Mod: `tool.call` result rewrite, plus `session.append` door `tool-result`. REPLACE. Fail-open without `.catch`; fail-closed with `.catch` returning `{ deny }` (tool.call) or a withheld row (session.append), within the 1 s grace.
   - Size: Bash inline about 30,000 chars, over it file path + 2,000-char preview; the raw file stays on disk up to 64 MiB (TOOLS:199). Read 25,000 tokens per call (TOOLS:544). The raw Bash file is protected only by the Read/Grep layer.
2. Built-in tool error (Bash non-zero exit, throw, interrupt)
   - Hook: PostToolUseFailure, CONTEXT ONLY -> no mechanism. Size: about 10,000 chars head+tail excerpt inline (TOOLS:200).
   - Mod: `tool.call` can not return `{ result, isError }` (PROBED 2.1.318 "does not match its output shape", hooks/secret-shield/register.ts:89-96, TRDD-337UVA3J). `{ deny: redact(ran.text) }` after `next`: INFERRED to arrive as an error with the redacted text (TYPES states the withheld prefix only for a non-error answer). Candidate path: `session.append` door `tool-result`, rewrite `content`, keep `is_error` (TYPES:16879-16882 allow it; PROBED only for a Bash error on 2.1.318; INFERRED for 2.1.352 and for thrown, interrupted and MCP errors). Structured toolUseResult in the jsonl: TYPES:16801-16802 says it is cut on rewrite; unmeasured (TRDD-5KLWOC0U).
3. MCP tool results
   - Hook: PostToolUse `updatedToolOutput` / `updatedMCPToolOutput`, REPLACE, no schema check. MCP errors -> PostToolUseFailure, no replace. Fail-open.
   - Mod: `tool.call`, `tool.run` `content`, `session.append` `tool-result`. Same fail rules.
4. Subagent hand-backs
   - Hook: foreground result: PostToolUse on `Agent` with `updatedToolOutput` (HOOKS:2574 points there for the parent; REPLACE INFERRED, shape untested). A `SubagentHandback` report is that call `message` input (HOOKS:2553): PreToolUse `updatedInput` INFERRED to rewrite it. SubagentStop: block/continue only. Background report arrives as a prompt: UserPromptSubmit (HOOKS:1445-1449), BLOCK only.
   - Mod: `agent.report` `{ text }`, REPLACE, fg and bg; throw before `next` -> report delivered as is (TYPES:6146-6175); a consumed report output file stays readable (TYPES:6166-6168). Parent row also at `session.append` (door `tool-result` fg; `delivery` or `prompt` bg, INFERRED). Subagent internal rows: `tool.call` and `session.append` carry `agentId`.
5. Background task notifications (run_in_background Bash, Monitor, bg agents)
   - Hook: UserPromptSubmit, BLOCK only; default timeout 30 s; timeout -> output discarded, prompt reaches Claude, unless `onFailure: "block"`, which then blocks it (fail-closed by refusal) (HOOKS:1451-1453).
   - Mod: `prompt.submit` origin `task-notification` (TYPES:13976): rewrite only when delivered into a running turn, not when it starts one (TYPES:14286); `{ drop }` always. `prompt.attachment` when delivered into a running turn (TYPES:13036). `session.append` door INFERRED `delivery` or `prompt` (`isMeta`). secret-shield scans `delivery`, and `prompt` only with `secret_shield_redact_prompts` (hooks/secret-shield/rows.ts:10, 15): possible gap, untested.
6. Cross-session messages
   - Hook: UserPromptSubmit, BLOCK only (HOOKS:1448); with `onFailure: "block"` a failed hook blocks the message (fail-closed by refusal).
   - Mod: `session.receive` REPLACE or consume before queueing; `session.send` for outbound. Fail-open without `.catch`.
7. Hook-injected context (any plugin SessionStart / UserPromptSubmit / PostToolUse additionalContext or stdout)
   - Hook: none; no hook sees another hook output.
   - Mod: `prompt.attachment` origin kind `hook` (TYPES:13044), REPLACE or null; `session.append` door `hook-context`; on a tool call also `ran.context` in `tool.call` (TYPES:20928-20934: past 100,000 chars each or 200,000 together, head + path). additionalContext is capped at 10,000 chars before injection (HOOKS:1014-1018).
8. User prompts (typed, pasted, queued)
   - Hook: UserPromptSubmit, BLOCK only; `suppressOriginalPrompt` hides the text from the block message only, it stays in transcript and prompt history (HOOKS:1510-1514). Timeout or crash: prompt goes on raw (fail-open); with `onFailure: "block"` (v2.1.295+, not on async hooks) a failure blocks the prompt (HOOKS:942, 1451-1453): fail-closed by refusal, never by redaction.
   - Mod: `prompt.submit` REPLACE (slash commands: `command.run`, `skill.prompt`); `session.append` door `prompt`. Fail-open unless `.catch` returns `{ drop }`.
9. File attachments (@-mentions, nested CLAUDE.md, memory, pasted images)
   - Hook: none (no PreToolUse for @-mention reads; InstructionsLoaded has no decision control).
   - Mod: `prompt.mention` deny/redirect; `prompt.attachment` text; `session.append` door `attachment` (TYPES:6814-6819: a file sent with a picture keeps its text at `prompt.attachment`, mask it there too); `prompt.context` for first-message CLAUDE.md blocks. Media blocks: drop only, never change (TYPES:16879-16881).

## 5. Content no mechanism can rewrite

- tool_use input and thinking blocks in history: session.append puts them back (TYPES:16881-16882). A secret the model copies into a tool call stays in its history; PreToolUse / tool.call change only what runs (INFERRED).
- Media (screenshots, images, PDF pages): drop only.
- Screen, SDK stream, Remote Control: may show a row before its rewrite (TYPES:6810-6812). MessageDisplay masks only assistant text on screen.
- OTel spans and analytics: capture the original output before hooks run (HOOKS:2207-2208).
- Raw bytes on disk: Bash working and persisted output files, prompt history, blocked-prompt text in the transcript (HOOKS:1510-1514), `queue` records ("the conversation never keeps", TYPES:16790-16793). A later Read is covered only by the Read layer.
- Model calls outside the loop: WebFetch page processing, server-side web search (INFERRED: they see raw content first).
- Sessions with no mod: `--bare`, `--safe-mode`, `disableAllHooks`, `allowManagedModsOnly`, `allowManagedHooksOnly` (MODREF settings table), remote agents and out-of-process teammates without the plugin, a mod unloaded after a crash.

## 6. Two redaction mods (jr-redact + secret-shield)

- One middleware chain per event; order among user-installed mods is set only by `dependencies` (EVENTS:300-311) -> their relative order is unknown (INFERRED).
- `tool.call`: the outer mod re-redacts the inner result; each `{ result }` is re-validated and remapped (no `ref`). Safe only if neither placeholder matches the other rules (untested). jr-redact passes `deny` and error results through raw (register.ts:11).
- Error text and every non-tool door: only secret-shield `session.append` reaches them; separate event, so chain order vs jr-redact does not matter.
- Cost: both run in the one shared hooks worker; double CPU, two toasts per hit; a blocking regex in either unloads that mod.
- TRDD-2V7OAUPE already plans to disable jr-redact in the wiring step.

What a redaction mod must do for error results:
1. Never return `{ result, isError }` from `tool.call` (shape refusal, PROBED 2.1.318).
2. Rewrite the tool_result row at `session.append` door `tool-result`: text `content`, keep `is_error`; `.catch` that withholds the row when `next` was not called (as hooks/secret-shield/register.ts:62-66 does).
3. Optional, at `tool.call`: on `ran.isError` with a hit, `return { deny: redact(ran.text) }` (INFERRED wording; probe first).
4. Redact `ran.context` as well, or rely on doors `hook-context` / `attachment`.
5. `.catch` on `tool.call` that answers `{ deny }` (withholds) even when `next.called`, so a crash after `next` does not pass the raw result (TRDD-D3R3DVFV open: hooks/secret-shield/register.ts:68 has none).

## 7. Loading a redaction mod in this project safely

State (VERIFIED): hooks/hooks.json top key `hooks` only, no `modules`, never had one (git log -S); module dirs hooks/secret-shield, hooks/janitor-agent, hooks/liveness, none loaded; .claude-plugin/ holds only plugin.json (no generated types); userConfig declares secret_shield_enabled (default true), secret_shield_block_files, secret_shield_redact_prompts.

Needed:
1. `"modules": ["./<one path>"]` beside `"hooks"` in hooks/hooks.json: "an array with one path, relative to this file" (MODREF Files table). Three register.ts exist -> list only ./secret-shield/register.ts, or add one entry module that calls each register (INFERRED: hooks then run in `on` call order).
2. Answer TRDD-TEP6F3A3 first: does an older Claude Code reject the whole hooks.json (else declare a minimum version); order vs the Python PostToolUse hooks (TYPES: tool.run answer -> PostToolUse -> tool.call resolves, INFERRED, so the mod redacts what scripts/hooks/post-mcp-response-sanitizer.py left); does CPV `--strict` accept `modules`.
3. Generate types with one interactive `claude --plugin-dir <repo>` load; then `claude plugin validate --strict`, `claude plugin test` in hooks/secret-shield, tsc.
4. `.catch` on every gating hook (tool.call missing, TRDD-D3R3DVFV).
5. Scan doors `command`, `queue`, `prompt` (task notifications), `compaction`, `notice` or document them (TRDD-ZMMGCH7C); decide on `agent.report`.
6. Keep each hook inside the 10 s own-time budget (TRDD-OD5Z90YL ReDoS harness, TRDD-MEYVDFJ9): a hook that blocks the worker unloads the mod and every door fails open.
7. Disable jr-redact in the same step, or accept the double pass (TRDD-2V7OAUPE).
8. Live probe per TRDD-2V7OAUPE: printf-built fake token in a Bash success, a Bash error and an MCP result; transcript shows the marker, never the token.

## 8. Untested (INFERRED)

- PostToolUse with `onFailure: "block"` still delivers the original output.
- PostToolUse `updatedToolOutput` on `Agent`; PreToolUse `updatedInput` on `SubagentHandback` `message`.
- `tool.call` `{ deny }` after an error result.
- Door of task notifications (`delivery` vs `prompt`).
- `tool.call` resolving after settings PostToolUse rewrites.
- jr-redact vs secret-shield chain order; placeholder cross-matching.
- WebFetch / web search content seen raw by other model calls.
