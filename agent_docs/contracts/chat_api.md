# Contract: chat_api

Status: REFINED in stage S3 (2026-10-11); CR-001 fix_005 (2026-10-11). Awaiting TEST_PASS on fix packs → STABLE.
Changelog:
- S3 Phase A (2026-10-11): channel-agnostic ChatService; HTML form + JSON; memory sessions; hints; traces; cards enrichment (ticket).
- S3 Phase B (2026-10-11): locked PRG 303; hints.filters simplified shape; JSON returns `trace_id` only; cards soft-fail.
- CR-001 / fix_005 (2026-10-11): results snapshot from stored full ids (no soft re-query); per-id card placeholders; price_range expected-only catch; view-service extraction.

- Purpose: HTTP and in-process boundary between browsers (and later Telegram) and the S2 agent. Does not change `agent_reply` semantics.
- Producer: `src/api/` (+ Jinja templates in `src/web/`). Consumer: browser, TestClient; future bot adapters.
- Depends on: `handle_turn` / `AgentReply` / `SessionState` (`agent_reply`); catalog hints via `category_list` / `get_all_filters`; product cards via ticket `s3_catalog_cards` (over `products_by_ids`).

## ChatService (in-process)

```
handle(channel: str, conversation_id: str, text: str) -> ChatTurnResult
reset(channel: str, conversation_id: str) -> None
get_messages(channel: str, conversation_id: str) -> list[ChatMessage]
```

- `channel`: `"web"` now; other values reserved (e.g. `"telegram"`).
- Loads/creates `SessionState`, calls `handle_turn(text, session, runtime)`, persists updated state + visible history, enriches product ids → cards, optionally attaches a trace summary for the HTML path.
- **Persistence (fix_005):** after `handle_turn`, keep the **in-memory** `SessionState` (including full ordered `ids` for results) — do not rebuild solely from a compact public `AgentReply.state` that omits long id lists (`agent_reply` § Full vs public ids).
- Input text is always plain user text (typed or built from a clarify button label). No structured choice payload.

### ChatTurnResult (logical shape)

```json
{
  "reply": { "...": "AgentReply fields" },
  "cards": [{"id": 0, "name": "", "price": "", "availability": "", "model_code": null, "attributes": {}}],
  "messages": [{"role": "user|assistant", "text": "", "status": null, "reason": null, "trace_id": null, "cards": [], "options": []}],
  "hints": {
    "categories": [{"slug": "", "label": "", "product_count": 0}],
    "filters": []
  }
}
```

- `cards` / per-message `cards`: see § Card enrichment. Length aligns with requested product ids when enrichment runs (placeholders for missing ids); empty only when there are no product ids.
- `hints.filters`: empty unless session is in search phase with a category; shape **locked** — `[{key, label, values: [{value, count}]}]` (from last `options` or simplified taxonomy).
- `messages`: last N turns (`max_history_messages` from `config/web.yaml`).

## Card enrichment (CR-001 / fix_005)

Producer: `src/api/cards_enrich.py` (+ optional tiny helper in `src/catalog/cards.py` / lookup). Consumers: ChatService, results-table row builder.

| Case | Behaviour |
|---|---|
| Ticket / module missing (`ImportError`) | Soft-fail: per-id placeholders with Russian copy **«карточка недоступна»** (or equivalent field the template already uses). Log at info. **Not** HTTP 500. |
| Individual id missing / soft-deleted | Soft-fail **per id**: found cards render; missing ids become placeholders **«карточка не найдена»**. Log the specific missing ids. **Not** HTTP 500. Must **not** treat “any missing ⇒ empty list” (`LookupError` on the whole batch as silent `[]`). |
| Unexpected DB / engine / programming errors | Do **not** mask as empty cards. Log at exception level and **fail the turn** / re-raise (route → 500 or agent `error` path as appropriate). |

`products_by_ids` / `cards_by_ids` may still raise `LookupError` for all-or-nothing callers (eval); UI enrich must use a partial path (loop, or a helper that returns found+missing).

## Results snapshot (CR-001 / fix_005)

When a `results` turn warrants an HTML table (`results_table_min_count` / shown vs count — unchanged gating):

1. Build rows from the **stored full ordered id list** in session memory (`SessionState.ids` after agent deliver, capped by `results_snapshot_max_rows`).
2. Enrich those ids to table rows (same card projection / placeholders as chat).
3. **Forbidden:** re-query via `find_product_ids` / second `get_products` as a soft-fallback; silent truncated fallback to chat-cap cards when the full list is missing or fetch failed.
4. If the agent could not populate the full id list → the turn is already `error` (agent contract); do not invent a partial snapshot from chat cards alone.
5. `availability_order` for any remaining catalog id ordering comes from **agent config** only — no duplicated literal default in `chat_view` (import `DEFAULT_AVAILABILITY_ORDER` only if a local default is unavoidable; prefer threading agent order).

Internal helpers may move from `routes_chat.py` into `ChatService` or a dedicated view-service module (`chat_view` / new module under `src/api/`) — HTTP paths and PRG behaviour unchanged.

### `db_price_range` (status line)

Catch **expected** validation / bad-filter errors only (`ValueError` and documented filter validation types). Unexpected exceptions: log at **exception** level; omit price bounds from the status line without masking the failure as a quiet info-level “no price”.

## HTTP

| Method | Path | Body | Response |
|---|---|---|---|
| GET | `/health` | — | `{"status":"ok"}` |
| GET | `/` | — | HTML chat page (history + hints from cookie session) |
| POST | `/` | form: `text` (required) | **PRG:** 303 redirect to `GET /` after one turn |
| POST | `/v1/chat` | JSON `{"text":"…"}` + cookie or `X-Conversation-Id` | JSON `ChatTurnResult` (or `{reply, cards, messages, hints}`) |
| POST | `/v1/session/reset` | — | clears session; new id via Set-Cookie; `{"ok": true}` |
| GET | `/v1/hints` | — | `{categories, filters}` for current session |
| GET | `/v1/traces/{trace_id}` | — | trace summary JSON (see below) or 404 |

Cookie: `conversation_id` (UUID, HttpOnly, SameSite=Lax, Path=/). Missing cookie → create.

Bind default: `127.0.0.1:8080`. No auth in S3.

### Clarify button → text

Server builds the submitted `text` from a facet value, Russian templates, e.g.:

- enum/str: `"{label}: {value}"`
- several values: one button per value (not multi-select in MVP)

Same field name as the free-text box (`text`) so one form handler serves both.

### Trace summary

```json
{
  "trace_id": "",
  "status": "",
  "reason": null,
  "category": null,
  "applied": {},
  "count": null,
  "classifier": null,
  "tool_events": [{"name": "", "arguments": {}, "result": {}}],
  "usage": {"input_tokens": 0, "output_tokens": 0, "latency_ms": 0},
  "state_before": {},
  "state_after": {}
}
```

Read-only scan of `data/traces/*.jsonl`. No secrets. Compact `result` (ids truncated, large blobs shortened) as in agent `_compact_tool_result` spirit.

### Errors

| Case | HTTP | Body / page |
|---|---|---|
| Empty text on JSON chat | 400 | `{"detail":"…"}` (agent may also return `bad_input` if called — prefer not calling) |
| Unknown trace_id | 404 | `{"detail":"not found"}` |
| Agent `status=error` | 200 | normal ChatTurnResult with error template (not 5xx) |
| Unhandled server fault | 500 | generic message; details in process log only |

## Config (`config/web.yaml`)

| Key | Meaning | Default (proposed) |
|---|---|---|
| `session_ttl_seconds` | idle session lifetime | `7200` |
| `max_history_messages` | visible turns kept | `50` |
| `show_trace_panel` | render trace `<details>` in HTML | `true` |
| `host` / `port` | documented defaults for run.sh | `127.0.0.1` / `8080` |
| `results_table_min_count` | soft threshold to offer results table | `5` |
| `results_snapshot_ttl_seconds` | in-memory snapshot TTL | `7200` |
| `results_snapshot_max_entries` | max snapshots kept | `64` |
| `results_table_page_size` | HTML table page size | `20` |
| `results_snapshot_max_rows` | max ids for full results list / agent full-id fetch | `500` |

No API keys in this file. `results_snapshot_max_rows` is also read by the agent runtime (threaded at app wiring) so deliver/`_ensure_products` can fetch the full ordered list without a second API-layer query.

## Success check

- Every public `AgentReply.status` reachable via TestClient + FakeLLM and rendered in HTML without exception.
- Clarify form submit equals typing the same string (same `handle_turn` path).
- Product ids in replies ⊂ DB; cards match ticket projection when available; missing ids show placeholders, not 500 / empty list.
- Results table pagination uses stored full ids; no soft re-query fallback.
- Trace endpoint returns the line for a turn just completed (when trace write succeeded).
- Reset clears agent state and history.

## Open points

- Cookie/session binding for traces/results and Secure/CSRF beyond loopback → ticket `s3_1_deploy.md` (not this contract’s MVP gate).
- Noscript clarify POST fallback → ticket `s3_clarify_noscript_and_ui.md`.
