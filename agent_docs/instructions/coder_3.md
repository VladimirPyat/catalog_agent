# Coder instructions — Stage 3 (web chat + ChatService)

Status: **INSTRUCTIONS_READY** (2026-10-11, Phase A ✅). Plan → `agent_docs/plans/stage_3.md`. Contracts → `chat_api`, `agent_reply` (options shape note). Tickets (do **not** implement here): `s4_product_lookup`, `s3_catalog_cards`, `s3_app_logging`, `s3_1_deploy`.

Run mode: default **sandbox** (offline, no network, no containers, no Playwright). Live LLM is **not** required for coder handoff — inject `FakeLLMClient` for smoke; real qwen is for human checklist / optional local run. Stay on Allowlist + sandbox; no Auto-review needed for this stage’s coding gate.

## Context

S2 delivered `handle_turn` / `AgentReply` / `SessionState` / JSONL traces. S3 adds a **channel-agnostic** chat service and a simple **HTML-form** UI so people can exercise every public status. Telegram is out of scope; keep the service ready for a later adapter.

**D-028 (hard):** do **not** edit `src/agent/`, `src/llm/`, `src/llm/prompts/`, `config/agent.yaml`, `config/llm/`, catalog CSV/DB/taxonomy data, `tool_schemas`, or `run_tool`. Soft-fail if `catalog.cards` is missing.

Read before coding: `stage_3.md`, `contracts/chat_api.md`, `contracts/agent_reply.md`, `frontend-coding.mdc` (Jinja layout), `documentation.mdc`. Note: `frontend-coding.mdc` still mentions `compromise` — **ignore**; D-027 removed that status. Render only statuses from `agent_reply`.

Write scope (only these):

| Path | Role |
|---|---|
| `config/web.yaml` | session TTL, history, trace panel, host/port docs |
| `src/api/` | app factory, deps, ChatService, routes, cards enrich, trace reader |
| `src/web/templates/` | `base.html`, `pages/chat.html`, `components/*` |
| `src/web/static/css/` | plain CSS (tokens as custom properties) |
| `src/web/static/js/` | optional progressive enhancement only |
| `scripts/dev/run.sh` | uvicorn wrapper |
| `manuals/architecture.md` | api + web flow |
| `manuals/configuration_guide.md` | `config/web.yaml` |
| `manuals/quickstart.md` | «Запуск веб-чата» |
| `manuals/manual_testing.md` | stub + section skeleton (Tester fills concrete HITL steps) |
| `manuals/index.md` | link `manual_testing.md` |
| `README.md` | link to `manual_testing.md` under Документация |

Do **not** edit `tests/` (@Tester), `.cursor/`, lockfiles, or add packages. `python-multipart` is already installed.

Conventions: docstrings Russian; identifiers/comments English; full type hints; pydantic `extra="forbid"` for wire models; `src/` never imports `dev`/`tests`/`scripts`. Templates: no `|safe` on user/catalog/LLM text; autoescape on. Russian UI copy lives in templates.

## Locked decisions (Phase A ✅)

1. **PRG:** `POST /` → process turn → **303** to `GET /` (cookie carries session).
2. **Clarify → text:** each facet value is a form submit with `text="{label}: {value}"` (same field as free text).
3. **`hints.filters` shape** (stable): `[{"key", "label", "values": [{"value", "count"}]}]` — empty unless `session.phase == "search"` and category set; prefer last reply `options` facets when present, else simplify from taxonomy for that category (values with counts; omit `price` or show range as text in sidebar only if easy — MVP may omit price from hint values).
4. **JSON `/v1/chat`:** return `{reply, cards, messages, hints}` where `reply` includes `trace_id`; **no** embedded full trace summary (client uses `GET /v1/traces/{id}`).
5. **Cards:** soft-fail — try `from catalog.cards import cards_by_ids`; on `ImportError` / missing module, leave `cards=[]` and in HTML show product id + short «карточка недоступна».
6. **Trace HTML:** server may load summary for the latest assistant message when `show_trace_panel: true` and render `<details>`; no JS required for expand/collapse.
7. **Concurrency:** per-`(channel, conversation_id)` threading lock; wait up to ~120s then 503/429 with a short Russian message (pick one code and document it — prefer **503** with `detail` for JSON, flash/banner for HTML).
8. **Bind:** `127.0.0.1:8080`, no auth.

## Steps

### 1. `config/web.yaml`

```yaml
session_ttl_seconds: 7200
max_history_messages: 50
show_trace_panel: true
host: "127.0.0.1"
port: 8080
```

Loader: pydantic model in `src/api/` (or thin helper) via existing `core.yaml_load.load_yaml`. No secrets.

### 2. `src/api/chat_service.py` — ChatService + MemorySessionStore

- Key `(channel, conversation_id)`; web channel constant `"web"`.
- Store: `SessionState`, visible messages (role, text, status, reason, trace_id, options, cards snapshot, product ids), `updated_at`.
- TTL eviction on access; `max_history_messages` trim.
- `handle(channel, conversation_id, text) -> ChatTurnResult`:
  - load/create state → `handle_turn(text, session, runtime)` → persist state from `reply.state` → append user + assistant messages → enrich cards → build hints → return.
- `reset(channel, conversation_id)`; `get_messages(...)`.
- Strip/normalize empty text before agent for JSON path (HTTP 400); HTML form may re-render with a banner.

### 3. `src/api/cards_enrich.py`

- `enrich_cards(session_factory, ids: list[int]) -> list[dict]`: open session, call `cards_by_ids` if importable; else `[]`. Never raise into the route for missing ticket.

### 4. `src/api/traces.py` (or under chat_service)

- `read_trace_summary(trace_id, traces_dir) -> dict | None`: scan `data/traces/YYYYMMDD.jsonl` for today and yesterday; return contract fields; compact large tool results; never log/return secrets.

### 5. `src/api/deps.py` + `src/api/main.py`

- Lifespan: create SQLAlchemy engine from settings, `refresh_filters`, `ToolContext`, `build_runtime(..., use_env_clients=True)` when keys exist.
- **Test seam:** `create_app(*, runtime: AgentRuntime | None = None, session_store=..., web_config=..., traces_dir=...)` so TestClient injects FakeLLM runtime without env keys.
- Mount `Jinja2Templates` + `StaticFiles` for `src/web/`.
- Put `ChatService` / runtime / config on `app.state` (name them clearly, e.g. `app.state.chat_service`).

### 6. Routes (`src/api/routes_chat.py` or split)

| Method | Path | Behaviour |
|---|---|---|
| GET | `/health` | `{"status":"ok"}` |
| GET | `/` | HTML chat page (history + hints + form); ensure cookie |
| POST | `/` | form field `text` → ChatService → 303 → `/` |
| POST | `/v1/chat` | JSON `{"text"}` + cookie or `X-Conversation-Id` → JSON turn result |
| POST | `/v1/session/reset` | reset + new cookie id → `{"ok": true}` |
| GET | `/v1/hints` | `{categories, filters}` |
| GET | `/v1/traces/{trace_id}` | summary or 404 |

Cookie: `conversation_id`, HttpOnly, SameSite=Lax, Path=/.

Clarify buttons: each value = separate form POSTing `text="{label}: {value}"` (or hidden input). «Новый диалог» → POST reset (form or button).

### 7. `src/web/` UI

Follow `frontend-coding.mdc` layout:

- `templates/base.html` + `templates/pages/chat.html` + `templates/components/` (message list, clarify buttons, product cards, trace details, hints sidebar, new-dialog control).
- `static/css/chat.css` (or `tokens.css` + `chat.css`) — no CDN, no external fonts.
- JS optional; chat **must** work with JS disabled (full page after PRG).
- Render explicitly for every public status: `bad_input`, `abuse_suspect`, `out_of_scope`, `category_unsupported`, `multiclass_unsupported`, `clarify` (+ reason), `results`, `error`.
- Results: cards when present; else id placeholders. Clarify: facet buttons. Show «показано N из M» when `len(cards|ids) < count` and count is known.
- Trace: `<details>` under assistant bubble when configured.

**Do not** put DB/catalog queries inside Jinja or under `src/web/` Python (there should be no web Python package logic beyond static/templates — all enrichment in `src/api/`).

### 8. `scripts/dev/run.sh`

```bash
#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/env.sh"
cd "$PROJECT_ROOT"
export PYTHONPATH="src:."
# host/port from config/web.yaml defaults; allow override via env if trivial
uv run --locked uvicorn api.main:app --app-dir src --host 127.0.0.1 --port 8080
```

Executable bit on. No DB writes, downloads, or deletes inside the wrapper.

### 9. Docs (Russian)

- `architecture.md`: ChatService, cookie session, HTML form + JSON twin, soft cards, trace endpoint; update «Структура проекта» only if new subfolders under `src/web/` need a one-line note (templates/static already listed).
- `configuration_guide.md`: section for `config/web.yaml`.
- `quickstart.md`: fill «Запуск веб-чата» (`run.sh`, open `http://127.0.0.1:8080/`, need DB + taxonomy + LLM key for real chat).
- `manual_testing.md`: create stub (title, purpose, empty checklist sections: start app, statuses, clarify-as-text, trace, new dialog, cards soft/hard). Link from `manuals/index.md` and `README.md`.
- Do **not** claim nearest-match / compromise in new text.

### 10. Offline smoke (coder, not committed tests)

With FakeLLM + mini taxonomy (reuse patterns from `tests/unit/agent_testlib.py` mentally — do not edit that file): `create_app(runtime=...)` → TestClient GET `/`, POST `/v1/chat` for `bad_input` / one `results` scripted path, GET trace, POST reset. Then `scripts/dev/check.sh` green.

### 11. Handoff

- Append `READY_FOR_TEST` to `agent_docs/progress/stage_3.md`.
- Note whether `catalog.cards` was importable in your environment (soft-fail path exercised or not).
- Do not start @Tester yourself unless the parent asks.

## Acceptance (coder-side)

- [ ] Every route in the table works via TestClient with injected FakeLLM runtime (no provider keys required).
- [ ] HTML form POST uses PRG; clarify buttons submit plain text through the same path as typing.
- [ ] Cookie session + reset + TTL config wired.
- [ ] Trace endpoint returns the line for a just-completed turn.
- [ ] Cards soft-fail does not 500 when `catalog.cards` missing.
- [ ] No forbidden tree edits (agent/llm/config llm|agent/catalog tools).
- [ ] `scripts/dev/check.sh` exit 0; `run.sh` present.
- [ ] Manuals updated; `manual_testing.md` stub + index/README links.
