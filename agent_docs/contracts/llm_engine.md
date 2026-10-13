# Contract: llm_engine

Status: REFINED in stage S2 (2026-10-10); CR-001 NICE-1 retry policy implemented in `efa325e` (offline tests `tests/unit/test_agent_invalid_tool_args.py`), no longer part of fix_005. Awaiting broad STABLE.
Changelog:
- S2 (2026-10-10): created from Architect open point + `llm-wrapper-design.mdc`; thin OpenAI-compatible wrapper; no pydantic-ai.
- CR-001 / fix_005 (2026-10-11): transport retry classification — 400 may retry; geo/403/401 fail-fast; 429/5xx/conn/timeout retry.
- S4 bugfix invalid-tool-args (2026-10-12): 400 and other 4xx no longer retried (only conn/timeout/408/409/429/5xx); tool-call arguments that are not a JSON object are echoed to history as `{}`.

- Purpose: one client interface for chat + tool calls used by the agent (classify / search tasks) and later extract/eval jobs.
- Producer: `src/llm/`. Consumers: `src/agent/`, optionally `dev/` jobs that already call LLMs.
- Stack: `openai` SDK + `httpx` against OpenAI-compatible `base_url`. **No** pydantic-ai (user 2026-10-10). Own validation loop for crooked structured JSON.

## Config

| File | Contents |
|---|---|
| `config/llm/providers.yaml` | per provider: `base_url`, `default_model`, `api_key_env` |
| `config/llm/<task>.yaml` | e.g. `classify.yaml`, `search.yaml`: `provider`, optional `model`, `temperature`, `retries` (transport), `prompt` path |
| Env | API keys only (`OPENAI_API_KEY`, … per `.env.example`); never in YAML |

Default provider for S2 agent tasks: **openai** (registry default model). Missing key of the selected provider → fail fast (`ValueError`), no silent provider fallback.

Agent thresholds (`max_results`, `mode`, …) live in **`config/agent.yaml`**, not here.

## Interface (logical)

- `complete(messages, *, tools=None, tool_choice=None, response_format=None) -> AssistantTurn`
- `AssistantTurn`: content and/or `tool_calls[]`, `usage` {input_tokens, output_tokens, latency_ms}, raw id for tracing.
- Transport **`retries`** (default 3, overridable per task): see § Transport retries; log and raise after exhaustion.
- Structured output: parse into pydantic models supplied by the caller; on validation failure, re-ask the model up to **`json_retries`** from `config/agent.yaml` (default 2) with a short repair hint; then raise / return error to orchestrator → public `error`.

## Transport retries (CR-001 NICE-1, done in `efa325e`)

Classify provider/`APIStatusError` (and equivalents) before sleeping/backoff:

| Class | Examples | Behaviour |
|---|---|---|
| Retryable transport | connection errors, timeouts, `408`, `409`, `429`, `5xx` | retry with existing backoff up to `retries` |
| Fail-fast (non-retryable) | **`400`** (a resend of the same request fails the same way), **`401`**, **`403`**, forbidden-region / geo-block style errors, every other **4xx** | raise immediately; do not burn the retry budget |

Do not treat “all `APIStatusError`” as transient. Log type/status without response bodies that might echo secrets.

Tool-call history (agent): when echoing the assistant `tool_calls`, arguments that do not parse as a JSON object are sent as `"{}"` (providers reject the whole request otherwise); the raw string stays in the trace `tool_events`, the tool result reports `bad_json`, and every echoed `tool_call_id` gets exactly one tool result (unprocessed calls after `finish` / `finish_classify` → `skipped`).
Before that, arguments that fail `json.loads` only because closing `}`/`]` are missing at the end (outside a string literal) are repaired once by appending the closers (`llm.tool_args.repair_json_args`) when the result is a JSON object; the repaired string is used for the tool, `finish` / `finish_classify` parsing and the history echo, the trace keeps the raw string plus `"args_repaired": true`; no other repairs.

## Prompts

- Versioned markdown under `src/llm/prompts/` (e.g. `classify_v1.md`, `search_v1.md`).
- Code injects dynamic blocks: category list (`slug`, `label`, `slug_alt`, `product_count`), filter schemas for the locked category, few-shot for unambiguous typo/slang.
- No secrets in prompts; no hardcoded category lists in prompt files.

## Multi-provider

Any OpenAI-compatible endpoint via `base_url`. Primary/backup failover is optional post-MVP; not required for S2 exit.

## Success check

- Live smoke: configured default provider returns a valid tool call or structured parse for a tiny fixture prompt.
- Offline: fake client / recorded-shaped unit tests for retry and JSON repair loop (no network).
- Keys never appear in traces or exceptions messages.

## Open points

- Exact default model strings per provider (verify live; may rename — masterplan R5).
- Whether classify uses `response_format` json_schema vs tool-shaped output — @Coder picks; contract only requires validated structured result.
- Local llama-cpp later (same interface).
