# Contract: llm_engine

Status: REFINED in stage 3.1 (2026-10-13, § Provider override and probe); REFINED in stage S2 (2026-10-10); CR-001 NICE-1 retry policy implemented in `efa325e`. Awaiting broad STABLE.
Changelog:
- Stage 3.1 (2026-10-13, user ✅): env `LLM_PROVIDER` overrides the provider of every task (model = that provider's `default_model`); probe module `python -m llm.probe <provider>`; container entrypoint switches to `LLM_PREFER_PROVIDER` only when the probe passes. Env unset → behaviour unchanged (S4 baseline unaffected, D-028).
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

Default provider for agent tasks: **qwen** (`default_model` `qwen-flash`, D-029, commit `566e2e1`). Missing key of the selected provider → fail fast (`ValueError`), no silent provider fallback.

## Provider override and probe (stage 3.1)

- `load_task_config(task)`: if env `LLM_PROVIDER` is set (non-blank, stripped) → `TaskConfig.provider = LLM_PROVIDER` and `TaskConfig.model = None` for **every** task (so `resolve_model` → that provider's `default_model`; `providers.yaml` stays the single list of providers + default models). The name must exist in `providers.yaml`, else `ValueError` naming the env var and the known providers (fail fast at startup). Unset / blank → YAML as today. Temperature, retries, prompt stay from the task YAML.
- One INFO log line at client creation: `llm task=<task> provider=<p> model=<m> source=<yaml|env>` (no key).
- Probe: `python -m llm.probe <provider> [--timeout SECONDS]` (module `src/llm/probe.py`, runtime code, imports only `src/` packages). Steps: provider in `providers.yaml`; key env non-empty (`load_provider_keys_from_dotenv()` first, for local runs); `GET /models` (OpenAI SDK `models.list()`) contains `default_model` (compare with and without a `models/` prefix); one `OpenAICompatibleClient.complete` with a tiny JSON prompt, `response_format={"type": "json_object"}`, `retries=0`, timeout default 20 s, result parses as a JSON object. Exit `0` = available, `1` = not available (any failure), `2` = usage error (unknown provider / bad args). Prints one line `probe provider=<p> model=<m> ok|fail: <short reason>` to stderr; never the key, never response bodies.
- Container entrypoint (`scripts/deploy/entrypoint.sh`): `LLM_PREFER_PROVIDER` non-empty and probe exit 0 → `export LLM_PROVIDER="$LLM_PREFER_PROVIDER"`; otherwise one log line and continue on the YAML provider. Then `exec uvicorn …`. The YAML files are never edited at runtime.
- Prod model choice from S4 eval = edit `default_model` in `providers.yaml` via git (not on the server).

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
