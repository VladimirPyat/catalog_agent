# Contract: chat_api

Status: REFINED in stage S3 (2026-10-11, Phase A — waiting ✅).
Changelog:
- S3 Phase A (2026-10-11): channel-agnostic ChatService; HTML form + JSON; memory sessions; hints; traces; cards enrichment (ticket).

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

- `cards` / per-message `cards`: empty if no products or cards ticket unavailable.
- `hints.filters`: empty unless session is in search phase with a category; then facet list suitable for sidebar (from taxonomy / last options). Shape may mirror get_options facets or a simplified `{key, label, values[{value, count}]}` — pick one in coder instructions and keep stable.
- `messages`: last N turns (`max_history_messages` from `config/web.yaml`).

## HTTP

| Method | Path | Body | Response |
|---|---|---|---|
| GET | `/health` | — | `{"status":"ok"}` |
| GET | `/` | — | HTML chat page (history + hints from cookie session) |
| POST | `/` | form: `text` (required) | HTML chat page after one turn (303 redirect to GET `/` **or** 200 re-render — choose one in coder_3; prefer **PRG**: 303 to GET) |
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

No API keys in this file.

## Success check

- Every public `AgentReply.status` reachable via TestClient + FakeLLM and rendered in HTML without exception.
- Clarify form submit equals typing the same string (same `handle_turn` path).
- Product ids in replies ⊂ DB; cards match ticket projection when available.
- Trace endpoint returns the line for a turn just completed.
- Reset clears agent state and history.
- No edits under `src/agent/`, `src/llm/`, prompts, `config/agent.yaml`, `config/llm/` for this contract.

## Open points

- Soft-fail vs hard-fail when cards ticket missing (recommend soft).
- Whether JSON `/v1/chat` embeds full trace summary or only `trace_id` (recommend `trace_id` only; HTML may inline a fetch or server-side include when `show_trace_panel`).
