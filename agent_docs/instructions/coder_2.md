# Coder instructions — Stage 2 (LLM + agent)

Status: **DRAFT — WAITING user ✅ on Phase A** (`agent_docs/plans/stage_2.md`). Do not treat as INSTRUCTIONS_READY until progress says so.
Plan → `stage_2.md`. Contracts → `agent_reply`, `llm_engine` (REFINED in S2). Human scenarios → `manuals/agent_scenarios.md`.
Run mode: offline work in sandbox; **live LLM calls need network escalation** (`full_network` first, then `all` per `tooling.mdc`). Prefer batching live smoke. Consider Cursor Run Mode **Auto-review** for the live portion of the stage, then switch back after TEST_PASS.

## Context

S1 delivered catalog tools (`run_tool`, `tool_schemas`, `get_all_filters` / `category_list`). S2 adds thin LLM client + agent orchestrator. No new dependencies (no pydantic-ai). User messages = Russian **templates** by status; LLM must not author `message`.

Read before coding: `stage_2.md`, `contracts/agent_reply.md`, `contracts/llm_engine.md`, `contracts/tools_api.md`, `llm-wrapper-design.mdc`, `manuals/agent_scenarios.md`.

Write scope: `src/llm/`, `src/agent/`, `src/core/` (only if needed to load `config/agent.yaml`), `config/llm/`, `config/agent.yaml`, `src/llm/prompts/`, `manuals/architecture.md`, `manuals/configuration_guide.md`, optional `tool_schemas` `limit` max = `max_ids`. Do **not** edit `tests/` (Tester), `.cursor/`, lockfiles, or add packages. Do not start UI (S3).

Conventions: docstrings Russian; identifiers/comments English; full type hints; pydantic `extra="forbid"` for wire models; `src/` never imports `dev`/`tests`/`scripts`.

## Steps

### 1. Config

- Add `config/agent.yaml` with `mode: dual`, `max_results: 10`, `max_ids: 20`, `step_cap: 6`, `json_retries: 2`.
- Add `config/llm/providers.yaml` (openai + stubs for other providers from `.env.example` key names) and task YAMLs for `classify` and `search` (provider openai, prompt paths, temperature, transport retries).
- Loader(s) with fail-fast on missing API key for the selected provider.

### 2. `src/llm/` — transport

- OpenAI-compatible client interface: chat + tool calls; usage/latency; transport retries from task config.
- Structured parse helper with repair loop up to `json_retries`.
- Factory by task name. No keys in logs.

### 3. Prompts

- `src/llm/prompts/classify_*.md`, `search_*.md` — English instructions OK inside prompts; inject category list / filter schemas from code. Few-shot for unambiguous slang/typos (S12). No hardcoded category slugs in the file body (dynamic block only).

### 4. `src/agent/` — orchestrator

- Pre-gate: empty → `bad_input`; JSON object / base64-like → `abuse_suspect`.
- `mode=dual`: classifier structured `{disposition, category}` → search loop with category-scoped tools + `finish`.
- `mode=single`: merged prompt path (same public statuses).
- Session memory: category, applied, count, ids, clarify_used.
- Map finish + policy → `agent_reply`; templates for all statuses in `manuals/agent_scenarios.md`.
- JSONL trace one line per user turn under `data/traces/` (gitignore already ignores traces).
- Public entrypoint e.g. `handle_turn(text, session, ctx) -> AgentReply` for live tests.

### 5. Catalog integration

- Use `refresh_filters` / in-memory taxonomy; `category_list` in classifier prompt; inject `tool_schemas(..., category=slug)` for search.
- Optionally set schema `limit` maximum to `max_ids`.
- Products only via `get_products`; never invent ids.

### 6. Docs

- Update `manuals/architecture.md` (llm + agent flow) and `manuals/configuration_guide.md` (`config/agent.yaml`, `config/llm/`).
- Keep `manuals/agent_scenarios.md` as human SSOT for scenario meanings (do not duplicate long tables into architecture).

### 7. Handoff

- `scripts/dev/check.sh` green for offline code.
- Note any live smoke already run; leave live suite to @Tester.
- Append READY_FOR_TEST style note only via progress if that is the project habit — otherwise report to parent.

## Acceptance (coder-side)

- Dual mode implements frozen scenarios offline with a fake LLM.
- Real client can call the default openai-compatible provider when keys exist.
- No pydantic-ai; no new deps; templates not model-written messages.
