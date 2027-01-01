# ScaleDown Migration Plan — ai-maestro-janitor

> Generated: 2026-12-02T05:03:26.004Z
> Report version: 1

## Current AI Architecture

**Partial discovery. One candidate for evaluation; no migration is ready.** The exact-file worker reported reading 1,261 eligible Git-listed paths: 1,212 Python and 49 TypeScript. One Python AST parse failed and its path was not retained. The worker used 24 concurrent readers against a one-reader limit. A prior search traversed an excluded development tree; its results were discarded. These are read counts, not proof of complete call-site coverage. No SDK inference call was confirmed. No live model requests or production edits were made for this evaluation.

**Recommendation for this codebase:** evaluate only `memgrep prose`, using synthetic query–atom pairs. The current Jev request sends `state.chunks` and per-chunk questions; ScaleDown's documented Decisions input is text or a document, so a URL swap is not equivalent. Start with one synthetic pair per request and a rewritten positive rubric: “Does this atom provide information that directly helps answer the question?” Use at least 20 labeled positives and 20 labeled negatives, including hard negatives, and hold out entire queries. Compare Jev and ScaleDown on Brier calibration, precision and recall at a tuned threshold, ranking, cost per usable result, and cold/warm latency. Mock fixtures exercise transport and result mapping, not relevance quality. Never use live memory, transcripts, or secrets in this evaluation. Any live integration needs separate approval, provider opt-in, provider/model/rubric-specific cache keys, and preserved partial-error behavior.

| Usage Pattern | Provider | Files | Purpose |
|---|---|---|---|
| Interactive semantic memory recall | Jev via TypeSafe, OpenRouter, or a configured gateway | `scripts/memgrep/src/memory.rs:9875,9957–9975,9991–10018`, `scripts/memgrep/src/jev.rs:231–265,294–324,675–713,870–909` | One verified production inference path. Each memory chunk supplies a description, keywords, body, and linked lessons for a yes/no relevance decision. The returned probabilities filter and rank recall hits. Only cache misses enter request batches. Explicit paths and LOCAL/USER scopes may contain private content. This is retrieval, not a blocking security classifier. |
| Development benchmark generation (out of scope for migration) | LLM Externalizer CLI (fixture generator only) | `tests/agent_context_bench/generate_corpus.py:59–69`, `scripts/agent_context_bench.py:20–28`, `scripts/lib/transcript_redact.py:285–302` | Of five llm-ext literal hits, one invokes a model to generate benchmark examples. This is open-ended generation, not extraction or summarization. The other four are documentation references. OAuth, usage, and lifecycle calls are not inference. |

## Summary

| Metric | Value |
|---|---|
| Python and TypeScript paths read (worker-reported) | 1,261 (partial discovery) |
| Verified production inference call sites | 1 (Rust) |
| Candidates for synthetic evaluation | 1 (classification, untuned) |
| Verified production inference providers | Jev via TypeSafe, OpenRouter, or a configured gateway |

### Call Complexity Breakdown

| Complexity | Count |
|---|---|
| simple | 1 |

## Prompt tuning status

> **Do not ship prompts, rubrics or tool descriptions written for another model as-is** (GPT, Claude, Jev, ...). They are drafts. Run `/slm-agent:optimize` on each call site against your own samples, then use the tuned winner. A call site is only **Ready** once it is Tuned (or you explicitly waive tuning).

**1 of 1 call sites are untuned.**

| File | Line | Opportunity | Status |
|---|---|---|---|
| `scripts/memgrep/src/jev.rs` | 891–896 | classification | **Untuned** |

## 1. Evaluate semantic recall with sd_classify

**Migration status:** Not ready. Savings are unmeasured.

| File | Line | Complexity | Confidence |
|---|---|---|---|
| `scripts/memgrep/src/jev.rs` | 891–896 | simple (2/5) | medium |

**Next step, with approval:** Use synthetic query–atom pairs only. The 20 positive and 20 negative pairs are a tuning minimum, not a held-out sample. Before tuning, lock the workloads, margins and sample size. Reserve at least 200 independent labeled held-out queries with known relevant atoms and hard negatives. Keep related queries together. Increase the planned sample from a separate pilot if needed for 90% power at the five-point quality margin. Tune the rubric and threshold on separate queries, then run one locked confirmation.

- **Quality:** At the locked thresholds, compare mean per-query precision, recall, and recall@5 against Jev on the same judged candidates. Each ScaleDown metric may fall by at most 5 percentage points. Report Brier score separately.
- **Latency:** Run five paired repetitions per held-out query per cache condition. Alternate provider order and isolate caches. Require ScaleDown end-to-end p95 at most 110% of Jev in both matched cold-cache and warm-cache workloads.
- **Cost:** Over the predefined workload mix, require billed cost per successful query at most 80% of a measured nonzero Jev baseline, including cache priming, retries and failed attempts.

Use paired one-sided 95% confidence bounds by resampling whole query groups, keeping all latency repetitions together. A bound that does not establish the margin, insufficient sample size, or an unmeasured baseline cannot pass. Do not change the provider until all criteria pass and migration is separately approved.

## 2. Model limits and what is NOT a fit

| Model | Endpoint | Limits |
|---|---|---|
| `sd_classify` | POST /classify (also POST /v1/scaledown, the Jev-compatible Decisions API) | Single-label: up to 20 labels. Multi-label (`multi_label: true`): up to 16 labels. Every label needs a rubric: a positive yes/no question. `chunks` batches up to 50 inputs against one label set (profile billed once). `reasoning` defaults to true and roughly doubles billed input tokens; send false unless you read it. |
| `sd_extract` | POST /v1/chat/completions (model: extract) | Define fields with `response_format` json_schema (preferred) or a flat top-level `entities` map. Up to 30 distinct values returned per entity type. Enum / oneOf-const properties are routed to the classifier (2-20 labels each). `$ref` / `$defs` are not supported: inline the schema. `threshold`, `top_n`, `context_chars`, `document`, `document_mime_type` are passed via extra_body. |
| `sd_summarize` | POST /v1/chat/completions (model: summarize) | `max_tokens` is capped at 1000 (default). `finish_reason: "length"` means the summary was cut off. System message carries optional style/focus instructions; last user message is the text. |
| `sd_toolcall` | POST /v1/chat/completions (model: toolcall) | Exactly ONE tool call per response: no parallel tool calls. 1-64 tools per request, unique names, `type: "function"` only. Always returns a tool call (`content` is always null); cannot decline. `tool_choice: "none"`, `stream: true` and `response_format` are rejected (400). Sampling params are accepted but ignored. Arguments always validate against the tool's JSON Schema. |
| `sd_compress` | POST /compress/raw/ | Compresses `context`; the `prompt` (question) is kept intact and must still be sent to your LLM. Result is nested under `results`: check `results.success`, fall back to the original context if false. |

**Keep these on a frontier LLM:**

- Streaming responses (toolcall does not stream).
- Parallel tool calls in a single response (toolcall returns exactly one).
- Free-form generation, chat, code writing, reasoning chains: keep a frontier LLM.
- Calls whose prompt mixes several tasks: decompose first; only move the narrow sub-tasks.

### What to tune per model

| Model | Prompt surface | Metric | First levers |
|---|---|---|---|
| `sd_classify` | label names + per-label rubrics (+ optional system_prompt) | Macro-F1 + confusion matrix (single-label); per-label precision/recall at the chosen threshold (multi-label); calibration (Brier / reliability) for noul-style yes/no questions; expected-value error for ordered scores | Rewrite each rubric as a specific positive yes/no question (no negations); Make rubrics independent: remove overlap that splits probability mass |
| `sd_extract` | entity names + descriptions (+ system instruction) | Per-field precision / recall / F1 with a real-vs-empty split (a field can't look good by returning nothing); exact-match for classification keys | Phrase descriptions as instructions ('Find the first and last name of the person'), not bare nouns; Use lowercase / Title Case labels; test synonyms for the label name |
| `sd_summarize` | system-message instructions (style, focus, length) | Faithfulness (no unsupported claims) + ROUGE vs. baseline + length/format compliance + truncation rate | State format and focus explicitly (bullets, audience, what to omit); Cap length via max_tokens (<= 1000) and watch finish_reason |
| `sd_toolcall` | tool names/descriptions, parameter descriptions/enums, system disambiguation rules | Tool-name accuracy + argument exact-match + schema-valid rate (BFCL-style), plus latency | Put formats in parameter descriptions ('city and state, e.g. Portland, OR'); Use enum for closed vocabularies; describe units/conventions |
| `sd_compress` | compression rate + what is passed as `prompt` vs `context` | Compression ratio AND downstream answer correctness with your LLM (never ratio alone) | Sweep `rate` ('auto' vs fixed values); Make sure the question goes in `prompt`, bulk text in `context` |

## ScaleDown HTTP API

All ScaleDown SLMs are called via REST. No SDK required.

**Base URL:** `https://api.scaledown.ai`
**Auth:** `x-api-key: $SCALEDOWN_API_KEY` (`/v1/chat/completions` also accepts `Authorization: Bearer $SCALEDOWN_API_KEY`)
**Docs:** https://docs.scaledown.ai/api-reference/

### sd_classify

```http
POST /classify
Content-Type: application/json
x-api-key: $SCALEDOWN_API_KEY

{
  "text": "<input text>",
  "labels": [
    { "name": "billing",   "rubric": "Does this describe a billing issue?" },
    { "name": "technical", "rubric": "Does this describe a technical issue?" }
  ],
  "reasoning": false
}
```

`reasoning` defaults to `true`, which adds a written explanation and roughly doubles the billed input tokens. Send `false` unless you read the `reasoning` field.

Response: `{ "top_label": "billing", "scores": { "billing": 0.99, "technical": 0.01 }, "labels": [...], "results": [...], "chunk_count": 1, "input_tokens": 250, "reasoning": "", "ocr_text": null }` — read `top_label` (and `scores` for the full distribution).

### sd_extract

```http
POST /v1/chat/completions
Content-Type: application/json
x-api-key: $SCALEDOWN_API_KEY

{
  "model": "extract",
  "messages": [
    { "role": "system", "content": "<optional global instruction>" },
    { "role": "user",   "content": "<input text>" }
  ],
  "entities": {
    "Name":  "Full name of a person",
    "Email": "Email address"
  }
}
```

Response: a standard `chat.completion`. The result is a JSON **string** in `choices[0].message.content`; parse it to get `{ "entities": [{ "text": "Alice", "type": "Name", "confidence": 0.98, "start": 0, "end": 5, "context": "..." }], "structured_result": null, "input_tokens": 229, "ocr_text": null }`. Group `entities[]` by `type` to get per-field values (up to 30 distinct values per type). `structured_result` is `null` for flat fields like these; it is only filled for nested object or array schemas.

### sd_compress

```http
POST /compress/raw/
Content-Type: application/json
x-api-key: $SCALEDOWN_API_KEY

{
  "context": "<retrieved documents or long background text>",
  "prompt":  "<user query or instruction>",
  "scaledown": { "rate": "auto" }
}
```

Response: `{ "results": { "success": true, "compressed_prompt": "...", "original_prompt": "...", "original_prompt_tokens": 4200, "compressed_prompt_tokens": 1400, "compression_ratio": 0.33 }, "successful": true, "total_original_tokens": 4200, "total_compressed_tokens": 1400, "num_successful": 1, "latency_ms": 52, "model_used": "gpt-4o" }`

The compression result is nested under `results` (a single object). Check `results.success`, then send `results.compressed_prompt` (the compressed **context**; the prompt is not folded in) together with your original prompt to the LLM.

### sd_summarize

```http
POST /v1/chat/completions
Content-Type: application/json
x-api-key: $SCALEDOWN_API_KEY

{
  "model": "summarize",
  "messages": [
    { "role": "system", "content": "Be concise." },
    { "role": "user",   "content": "<document to summarize>" }
  ],
  "max_tokens": 1000
}
```

Response: a standard `chat.completion`. Parse `choices[0].message.content` (a JSON string) to get `{ "summary": "...", "input_chars": 4200, "output_chars": 380, "latency_ms": 120, "input_tokens": 1050, "finish_reason": "stop", "notice": null, "ocr_text": null }` and read `summary`. `max_tokens` is capped at 1000; `finish_reason: "length"` means the summary was cut off.

### sd_toolcall

```http
POST /v1/chat/completions
Content-Type: application/json
x-api-key: $SCALEDOWN_API_KEY

{
  "model": "toolcall",
  "messages": [{ "role": "user", "content": "Book Le Petit Bistro for 2 tonight at 8pm" }],
  "tools": [{ "type": "function", "function": { "name": "book_restaurant", "description": "Book a table", "parameters": { "type": "object", "properties": { "restaurant": { "type": "string" }, "party_size": { "type": "integer" }, "time": { "type": "string" } }, "required": ["restaurant", "party_size", "time"] } } }]
}
```

Response: a standard `chat.completion` with `content: null` and exactly one `choices[0].message.tool_calls[0]` (`function.name` is always one of your tools; `function.arguments` is a JSON string that validates against its schema). `finish_reason` is always `"tool_calls"`. Not supported (400): `stream`, `response_format`, `tool_choice: "none"`, empty `tools`; max 64 tools. Accepts text, image (url/base64) and file inputs in messages.

### Decisions API (synthetic evaluation only)

Official reference: [Decisions API](https://docs.scaledown.ai/api-reference/decisions.md).

`POST /v1/scaledown` evaluates one state. A plain string is shorthand for `{"text":"..."}`. The state object accepts `text` and/or a base64 `document` with `document_mime_type`; `state.chunks` is not documented for this endpoint.

The rubric is untuned; this example was not run. Read `answers.relevant.noul` as a 0–1 score, not a Boolean.

```json
{
  "model": "classify-1",
  "state": {
    "text": "Question: What color is the notebook? Atom: The notebook has a blue cover."
  },
  "questions": {
    "relevant": {
      "type": "noul",
      "instructions": "Does the atom directly help answer the question?"
    }
  }
}
```

### Batch API

```http
POST /v1/batches        # JSONL, max 50 lines: {"custom_id","method":"POST","url":"/v1/chat/completions","body":{"model":"extract|summarize|classify", ...}}
GET  /v1/batches/{id}   # poll until status is completed | failed
GET  /v1/batches/{id}/output   # JSONL, one line per custom_id; parse choices[0].message.content as JSON
```

### OpenAI SDK / OpenRouter

Point an unmodified OpenAI client at `https://api.scaledown.ai/v1` with your ScaleDown key and `model` set to `extract`, `summarize` or `toolcall` (`-1` suffix pins version 1). Also listed on OpenRouter as `scaledown/<model>`.

### Errors

| Status | Meaning | Fix |
|---|---|---|
| 401/403 | Missing or wrong key | Send the key in `x-api-key` (chat completions also accepts `Authorization: Bearer`) |
| 404 / DNS | Wrong host or path | The API host is api.scaledown.ai; check the path (e.g. /v1/chat/completions or /classify) |
| 400 | Contract violation | Toolcall: non-empty tools, no stream/response_format/tool_choice none. Batch: <= 50 items, model must be extract/summarize/classify |
| 422 | Malformed body | classify: labels need name+rubric and <= 20; extract: classification key needs 2-20 labels; unreadable document |
| 429 / 503 | Backpressure | Retry with exponential backoff + jitter; never silently fall back to a wrong answer |
| 502 | Transient upstream | Idempotent: safe to retry with backoff |

Get a free API key (50M tokens free) at: https://scaledown.ai/dashboard

---
*Generated by ScaleDown Migration Agent at 2026-12-02T05:03:26.004Z · Report schema v1*
