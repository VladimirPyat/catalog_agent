# Stage 3 — Web chat for people (parallel with S4)

Status: INSTRUCTIONS_READY (2026-10-11, Phase A ✅ → Phase B). Masterplan v3.3 row S3 (parallel with S4, D-028). Depends on S2 DONE (agent baseline commit `0d471d0`). Instructions → `coder_3.md`, `tester_3.md`.
Changelog:
- pass 1 (2026-10-11): user answers Q1–Q12 applied; channel-agnostic ChatService + HTML form UI; product cards via parallel ticket; deploy/logging/backend catalog work in tickets (not in this stage’s coder scope).
- Phase B (2026-10-11): user ✅ Phase A; `instructions/coder_3.md` + `tester_3.md` READY. Locked: PRG 303, hints.filters simplified shape, JSON without embedded trace, cards soft-fail.

## 0. Scope

Masterplan S3 exit: chat renders every `agent_reply` status — clarify buttons, product cards, trace panel. Verified by TestClient tests per status + manual check of S2 queries in the browser.

**In scope (this stage — `src/api/`, `src/web/`, `tests/web/`, wrappers, manuals)**

- Channel-agnostic chat service over `handle_turn` (web now; Telegram later on the same service).
- HTTP: health, chat (HTML form + JSON), session reset, trace read, catalog hints, product cards (consume ticket).
- Jinja2 chat page: messages, clarify as form submits, product cards, collapsible trace, sidebar hints, «Новый диалог».
- In-memory sessions with configurable TTL; conversation history in session (last N messages).
- Offline TestClient tests with `FakeLLMClient` (no Playwright).
- Manual browser checklist in `manuals/manual_testing.md`.
- `scripts/dev/run.sh`; fill `manuals/quickstart.md` «Запуск веб-чата».

**Out of scope**

- Telegram bot (post-S3; same ChatService).
- Agent / LLM / catalog tool behaviour changes; `compromise` / show-as-is / nearest match (D-027).
- Playwright / browser automation (no dep; deferred).
- Deploy, reverse proxy, IP rate limits → ticket `s3_1_deploy.md` (stage 3.1).
- App-wide file logging → ticket `s3_app_logging.md`.
- Implementing `src/catalog/lookup.py` / `cards.py` → tickets `s4_product_lookup.md` + `s3_catalog_cards.md` (S3 consumes after TEST_PASS).
- Eval (S4), complex scenarios (S5).

**D-028 rule:** do not edit `src/agent/`, `src/llm/`, prompts, `config/agent.yaml`, `config/llm/`, or catalog data for UI reasons. Catalog additions are non-tool lookups/cards only (tickets); they must not touch `tool_schemas` / `run_tool` / orchestrator.

## 1. Architecture (frozen from answers)

### 1.1 Channel-agnostic service

```
Browser ──HTML form POST──► src/api (routes)
Telegram (later) ──JSON──► src/api (routes)
                              │
                              ▼
                     ChatService.handle(channel, conversation_id, text)
                              │
              ┌───────────────┼───────────────┐
              ▼               ▼               ▼
        SessionStore    handle_turn      cards_by_ids
        (memory+TTL)   (agent, S2)     (ticket; optional if no ids)
              │
              ▼
        ChatTurnResult { reply: AgentReply, cards[], messages[], hints, trace_summary? }
```

- Key: `(channel, conversation_id)`. Web channel = `"web"`; cookie holds `conversation_id` (UUID, HttpOnly, SameSite=Lax).
- `SessionStore` keeps: `SessionState` (agent), visible `messages` (role/text/status/products/options/trace_id/cards snapshot), `updated_at`.
- TTL from `config/web.yaml` (`session_ttl_seconds`); expired → new empty session. No durable store in MVP.
- Concurrent POSTs for the same conversation: in-process lock (one turn at a time); second request waits or gets 429 with a short Russian message — pick **wait with timeout ~120s** for HTML form (simpler UX).

### 1.2 Clarify buttons = plain user text (Q3)

- Each clarify control is a **form submit** (or same POST field) whose body text is a short Russian hint string built by the API from the facet, e.g. `Производитель: Palit` / `Модель: RTX 5070`.
- Same path as typing: `ChatService` → `handle_turn(text, …)`. No structured choice API; no agent change; S4 baseline unchanged.
- Sidebar / empty-state **hints** (not agent input): available categories (`category_list`); when `session.phase == search` and category set, show filter keys/values from `get_all_filters` / last `options` so the user knows what to type. Rendered by the server on every page load.

### 1.3 HTML form UI (Q8)

- Primary UX: server-rendered page `GET /` + `POST /` (or `POST /chat`) with `application/x-www-form-urlencoded` / multipart.
- `python-multipart` is **already installed** (masterplan v3.1 / `pyproject.toml`) — no new dependency for S3.
- Minimal vanilla JS optional only for collapsible trace / focus; chat must work with JS disabled (form POST + full page re-render).
- JSON twin for the same ChatService: `POST /v1/chat` (`Content-Type: application/json`) for TestClient and future Telegram. Same response body shape as the contract (no HTML).

### 1.4 Product cards (Q4–Q5) — consume ticket

- Raw rows: ticket `s4_product_lookup.md` → `products_by_ids`.
- UI projection: ticket `s3_catalog_cards.md` → `src/catalog/cards.py` + `config/cards.yaml` (which product fields / attribute keys to expose; defaults = name, price, availability, model_code; attributes empty or minimal until config filled).
- API enriches `AgentReply.products` ids → `cards[]` for HTML and JSON. If the cards ticket is not green yet, UI shows id + «карточка недоступна» and still renders statuses (soft dependency called out in Phase B).

### 1.5 Trace panel (Q6)

- Each reply already has `trace_id`. JSONL lives in `data/traces/YYYYMMDD.jsonl`.
- `GET /v1/traces/{trace_id}` reads that day’s file (and optionally yesterday) and returns a safe summary: status, reason, category, applied, count, classifier, tool_events (name + compact args/result), usage, state_before/after. Never API keys.
- HTML: `<details>` under the assistant message when `config/web.yaml` `show_trace_panel: true` (default true for local debug).
- **App text logging** (file handlers, levels): not in S3 code path — ticket `s3_app_logging.md`. Fact: today only ad-hoc `logging.getLogger(__name__)` in agent/llm/live tests; no `basicConfig` / file handler in `src/core`.

### 1.6 Session UX (Q7, Q10)

- «Новый диалог» → clears store entry + new cookie id.
- History: last `max_history_messages` (default 50) user/assistant turns stored in session and re-rendered on `GET /`.

### 1.7 Bind / auth (Q12)

- Bind `127.0.0.1:8080` via `scripts/dev/run.sh` / uvicorn defaults. No auth in S3.
- Deploy + IP daily quota (~20) → stage 3.1 ticket only.

## 2. Modules and files (planned)

| Path | Role |
|---|---|
| `config/web.yaml` | session TTL, max history, show_trace_panel, host/port defaults (no secrets) |
| `src/api/main.py` | FastAPI app factory, lifespan (DB engine, refresh_filters, AgentRuntime with `use_env_clients` when keys present / inject Fake in tests) |
| `src/api/deps.py` | shared runtime, session store, settings |
| `src/api/chat_service.py` | ChatService + MemorySessionStore |
| `src/api/routes_chat.py` | `GET/POST /`, `POST /v1/chat`, `POST /v1/session/reset`, `GET /v1/traces/{id}`, `GET /v1/hints`, `GET /health` |
| `src/api/cards_enrich.py` | call `cards_by_ids` (thin adapter; fails soft) |
| `src/web/templates/chat.html` (+ partials if needed) | layout, form, messages, buttons, cards, trace `<details>`, hints sidebar |
| `src/web/static/chat.css` | plain CSS |
| `src/web/static/chat.js` | optional progressive enhancement only |
| `scripts/dev/run.sh` | `source env.sh` + uvicorn `api.main:app --app-dir src --host 127.0.0.1 --port 8080` |
| `tests/web/` | TestClient + FakeLLM; no live LLM required for gate |
| `manuals/manual_testing.md` | HITL browser steps (S2 pack subset) |
| `manuals/architecture.md`, `configuration_guide.md`, `quickstart.md`, `index.md` | as in documentation.mdc |

Exact file list locked in `instructions/coder_3.md`.

## 3. Contracts

| Contract | Action |
|---|---|
| `contracts/chat_api.md` | **NEW** — HTTP + ChatService shapes (this stage) |
| `contracts/agent_reply.md` | amend: real `options` = get_options facets; S3 button text mapping; remove stale show-as-is as S3 work |
| `contracts/tools_api.md` | open point already points at lookup; add cards ticket cross-ref |
| `contracts/index.md` | register `chat_api` |

## 4. Verification

| Gate | How |
|---|---|
| Offline | `scripts/dev/check.sh`; `pytest tests/web/ -q` with FakeLLM covering each public status + reset + hints + trace endpoint + form POST round-trip |
| Manual | `manuals/manual_testing.md`: start `run.sh`, run a few S2 queries (qwen), check clarify buttons as text, cards, trace panel, new dialog |
| Live HTTP smoke | optional, not a stage gate (user: FakeLLM for UI tests; Playwright deferred) |

## 5. Parallel tickets (not Phase B of this stage)

| Ticket | Why |
|---|---|
| [`s4_product_lookup.md`](../drafts/tickets/s4_product_lookup.md) | `skus_by_ids` / `products_by_ids` (S4 + raw data for cards) |
| [`s3_catalog_cards.md`](../drafts/tickets/s3_catalog_cards.md) | `cards.py` + `config/cards.yaml` projection for UI |
| [`s3_app_logging.md`](../drafts/tickets/s3_app_logging.md) | process logging config + optional file under `data/logs/` |
| [`s3_1_deploy.md`](../drafts/tickets/s3_1_deploy.md) | deploy / bind / IP daily quota (~20) when moving off localhost |

## 6. Open points

Phase A ✅ closed. Soft order unchanged: lookup → cards → enrich; S3 ships with soft-fail cards if tickets lag.

## 7. Carry-over

- Telegram adapter on ChatService (post-S3).
- Show-as-is button (needs agent change → D-028 re-baseline).
- Playwright e2e when user approves the dep.
- Rename `multiclass_unsupported` (existing ticket).
