# Contract: chat_api

Status: REFINED in stage 3.1 (2026-10-13, § Stage 3.1 — public deploy); before: REFINED in stage S3 (2026-10-11); fix_006 (2026-10-12); fix_008 (2026-10-13); CR-001 fix_005 API-only TEST_PASS (2026-10-13). STABLE after stage 3.1 TEST_PASS.
Changelog:
- Stage 3.1 (2026-10-13, user ✅): request quota per IP (MSK day, salted hash, in memory) + header counter in test mode; no-results loop cap (`max_clarify_streak`, ticket `s3_1_no_results_cap`); message length cut; results ownership; trace route gated by `show_trace_panel`; Origin/Referer check on POST; cookie `Secure` flag; OpenAPI and JSON API flags; config path from `WEB_CONFIG_PATH`; traces-dir writability check at startup (CR-001 IMP-2, API part).
- S3 Phase A (2026-10-11): channel-agnostic ChatService; HTML form + JSON; memory sessions; hints; traces; cards enrichment (ticket).
- S3 Phase B (2026-10-11): locked PRG 303; hints.filters simplified shape; JSON returns `trace_id` only; cards soft-fail.
- CR-001 / fix_005 (2026-10-11, superseded 2026-10-13): stored-full-ids snapshot design → moved to ticket `s4_agent_cleanup_cr001` (agent part of IMP-4).
- CR-001 / fix_005 rev (2026-10-13, user decision, API-only): per-id card placeholders `not_found` / `unavailable` (no HTTP 500 for a missing card); results snapshot keeps the re-query but has no fallback — failure → no token / no link + error log; `db_price_range` catches `ValueError` (fallback) and `SQLAlchemyError` (log) only; snapshot `availability_order` from agent config only; `routes_chat.py` split into route modules (§ Route modules).
- S3 UI pack / fix_006 (2026-10-12): clarify facets = submit buttons of a POST form (noscript, IMP-8) + JS compose; «Уже учтено» chips cancel → `убери фильтр «…»` text; header «Прайс» link; config `price_list_url` (no local file route — user 2026-10-12).
- fix_006 Amendment A1 (2026-10-12): status line + «Уже учтено» chips (+ «×», empty state) render only while `SessionState.phase == "search"` (latest reply `clarify`); hidden after `results` — the next query is a new search (`agent_reply` § State). Closes DEF-006-1 as expected behaviour.
- fix_008 (2026-10-13, user decisions): (A) «Уже учтено» chips = checkbox toggles `remove_filter=<key>` inside the main chat form; removal applied by `ChatService` to the stored `SessionState.applied` before `handle_turn`, only on Submit with text; JSON twin `remove_filters: list[str]`; `убери фильтр «…»` text / `remove_text` / `data-remove-phrase` / separate chips form removed. (B) assistant `ChatMessage.category_label` (taxonomy label of `reply.category`). (C) app console logging at `LOG_LEVEL` (default INFO) on startup.

- Purpose: HTTP and in-process boundary between browsers (and later Telegram) and the S2 agent. Does not change `agent_reply` semantics.
- Producer: `src/api/` (+ Jinja templates in `src/web/`). Consumer: browser, TestClient; future bot adapters.
- Depends on: `handle_turn` / `AgentReply` / `SessionState` (`agent_reply`); catalog hints via `category_list` / `get_all_filters`; product cards via ticket `s3_catalog_cards` (over `products_by_ids`).

## ChatService (in-process)

```
handle(channel: str, conversation_id: str, text: str, *, allow_empty: bool = False,
       remove_filters: Sequence[str] | None = None) -> ChatTurnResult
reset(channel: str, conversation_id: str) -> None
get_messages(channel: str, conversation_id: str) -> list[ChatMessage]
```

- **`remove_filters` (fix_008):** filter **keys** (never values) to drop from the stored `SessionState.applied` under the session lock, **before** `handle_turn`. Applied only when the stored `state.phase == "search"`; otherwise ignored. Keys not in `applied` (or blank) are ignored. One INFO log line per call with non-empty `remove_filters`: removed keys, ignored keys, phase (conversation id truncated to 8 chars; no filter values). Empty-text rejection (`EmptyTextError`) happens before the lock — no removal without a turn. `count` / `ids` / `options` are left as they are; the agent re-searches on this turn (refine: `Current filters` = the reduced `applied`; all removed → no `Current filters` prefix, agent behaviour unchanged).

- `channel`: `"web"` now; other values reserved (e.g. `"telegram"`).
- Loads/creates `SessionState`, calls `handle_turn(text, session, runtime)`, persists updated state + visible history, enriches product ids → cards, optionally attaches a trace summary for the HTML path.
- Persistence: after `handle_turn` the stored state is `SessionState.model_validate(reply.state)` (full-id persistence → ticket `s4_agent_cleanup_cr001`).
- Input text is always plain user text (typed or built from a clarify button label). No structured choice payload.

### ChatTurnResult (logical shape)

```json
{
  "reply": { "...": "AgentReply fields" },
  "cards": [{"id": 0, "name": "", "price": "", "availability": "", "model_code": null, "attributes": {}}],
  "messages": [{"role": "user|assistant", "text": "", "status": null, "reason": null, "trace_id": null, "cards": [], "options": [], "category_label": null}],
  "hints": {
    "categories": [{"slug": "", "label": "", "product_count": 0}],
    "filters": []
  }
}
```

- `cards` / per-message `cards`: see § Card enrichment. One entry per product id (capped at `max_results`), same order; a card is either a real card or a placeholder `{"id", "placeholder"}`; empty only when there are no product ids.
- `hints.filters`: empty unless session is in search phase with a category; shape **locked** — `[{key, label, values: [{value, count}]}]` (from last `options` or simplified taxonomy).
- `messages`: last N turns (`max_history_messages` from `config/web.yaml`).
- `messages[].category_label` (fix_008): on **assistant** messages = taxonomy `label` of `reply.category` (e.g. `"Процессоры"`); `null` for user messages, when `reply.category` is null, or when the slug is not in the taxonomy. `reply` (`AgentReply`) is unchanged — `reply.category` stays the slug. The same label is used inside `reply.message` (`agent_reply` § Message templates).

## Card enrichment (CR-001 / fix_005)

Producer: `src/api/cards_enrich.py` over `catalog.cards.cards_by_ids` (unchanged; all-or-nothing `LookupError` for eval callers). Consumers: ChatService (chat cards), results snapshot (table rows).

- `load_cards(session_factory, ids)`: one batch `cards_by_ids`; on `LookupError` → warning log, then per-id `cards_by_ids(session, [id])`, missing id → placeholder `not_found`. Returns one entry per id, input order. `SQLAlchemyError` and other exceptions propagate.
- `enrich_cards(session_factory, ids)` (chat): `load_cards`; `SQLAlchemyError` → `logger.exception` (with ids) and every id → placeholder `unavailable`. Other exceptions propagate (no `except Exception`).

Placeholder card (JSON `cards[]` and `messages[].cards[]`): exactly `{"id": <int>, "placeholder": "not_found" | "unavailable"}`; real cards never carry `placeholder`.

| Case | Behaviour | UI |
|---|---|---|
| Id unknown / soft-deleted | found cards render; that id → `not_found`; warning log with ids; HTTP 200 | «Товар #id» + «карточка не найдена» |
| DB error (`SQLAlchemyError`) while loading cards | all ids → `unavailable`; `logger.exception`; HTTP 200 | «Товар #id» + «карточка недоступна» |
| Other errors (programming, broken `config/cards.yaml`) | propagate → generic 500 (§ Errors) | — |

## Results snapshot (CR-001 / fix_005)

When a `results` turn warrants an HTML table (`results_table_min_count` / shown vs count — unchanged gating), the API re-queries ids: `find_product_ids(category, applied, availability_order, limit=min(count, results_snapshot_max_rows))` → `load_cards` → table rows (placeholder card → row name `Товар #id — карточка не найдена|недоступна`).

- `availability_order` = `config/agent.yaml` `availability_order` (runtime `AgentConfig`); no default literal in `src/api/`.
- **Failure = no table** (user 2026-10-13): no category, `SQLAlchemyError` / `ValueError` from the re-query or card load, or zero ids → `logger.exception` / warning (category + filter **keys** only), nothing stored, no `results_token`, no «Открыть все …» link. The chat turn is unaffected (status `results`, chat cards, «показано N из M»). No fallback rows from chat cards / public `products`.
- Other exceptions propagate (generic 500).
- Full-id storage in the session instead of the re-query → ticket `s4_agent_cleanup_cr001` (agent part of IMP-4).

### `db_price_range` (status line)

Two attempts: applied filters, then `{}` when filters are non-empty.

- `ValueError` (filter validation in `catalog.query`, e.g. stub keys) → info log, next attempt (documented fallback to the category-wide range).
- `SQLAlchemyError` → `logger.exception`, return `None` at once (status line without «по цене»).
- Other exceptions propagate.

### Route modules (fix_005, NICE-2)

`src/api/routes_chat.py` is an aggregator `router` (imported by `main.py`) that includes `routes_html.py` (`GET /`, `POST /`, `POST /session/reset`), `routes_json.py` (`GET /health`, `POST /v1/chat`, `POST /v1/session/reset`, `GET /v1/hints`), `routes_results.py` (`GET /results/{token}`, `GET /v1/traces/{trace_id}`). Shared helpers: `http_common.py` (cookie, app.state accessors, busy response), `chat_page.py` (HTML page context), `results_snapshot.py` (store snapshot + token). Paths, methods and route names (`chat_get`, `chat_post`, `chat_json`, `session_reset`, `session_reset_html`, `hints`, `get_trace`, `results_table`, `health`) are unchanged.

## HTTP

| Method | Path | Body | Response |
|---|---|---|---|
| GET | `/health` | — | `{"status":"ok"}` |
| GET | `/` | — | HTML chat page (history + hints from cookie session) |
| POST | `/` | form: `text` (required), `remove_filter` (optional, repeated; filter keys — fix_008) | **PRG:** 303 redirect to `GET /` after one turn; empty `text` → 400 page, no removal |
| POST | `/v1/chat` | JSON `{"text":"…", "remove_filters": ["brand"]}` (`remove_filters` optional, default `[]` — fix_008) + cookie or `X-Conversation-Id` | JSON `ChatTurnResult` (or `{reply, cards, messages, hints}`) |
| POST | `/v1/session/reset` | — | clears session; new id via Set-Cookie; `{"ok": true}` |
| GET | `/v1/hints` | — | `{categories, filters}` for current session |
| GET | `/v1/traces/{trace_id}` | — | trace summary JSON (see below) or 404 |
Cookie: `conversation_id` (UUID, HttpOnly, SameSite=Lax, Path=/; `Secure` when `cookie_secure: true` — stage 3.1). Missing cookie → create.

Bind default: `127.0.0.1:8080`. No auth in S3. Stage 3.1 gates (flags, quota, Origin check, ownership) → § Stage 3.1 — public deploy.

### Clarify button → text

Server builds the submitted `text` from a facet value, Russian templates, e.g.:

- enum/str: `"{label}: {value}"`
- several values: one button per value (not multi-select in MVP)

Same field name as the free-text box (`text`) so one form handler serves both.

**Progressive enhancement (fix_006, IMP-8):** facet values are `<button type="submit" name="text" value="{label}: {value}" data-append="…">` inside one `POST /` form (`data-clarify-compose`). Without JS a click sends the turn. With JS `clarify_compose.js` prevents the submit and appends the phrase into `#chat-text`; only the main Submit sends one turn (multi-select by composing).

### Applied chips → removal toggles (fix_006, reworked in fix_008)

- «Уже учтено» chips are built server-side from `SessionState.applied` (the same `applied` the agent returned in the last turn). No client-side filter state.
- **Visibility (A1):** the selection block — status line, chips with «×», empty state «фильтры пока не заданы» — renders only while `SessionState.phase == "search"` (latest assistant reply `clarify`, next turn is a refine with `Current filters`). After `results` / `error` / classifier refusals (`phase == "classify"`) it is hidden; JSON `reply.applied` is unaffected.
- Each chip view model: `{key, label, value}` (fix_008: no `remove_text`).
- **Markup (fix_008):** chips live **inside the main chat form** (`form.chat-form`, the one with `#chat-text` and «Отправить»), in a `<fieldset class="applied-filters">`. Each chip has `<input type="checkbox" name="remove_filter" value="{key}">` (unchecked by default) styled via CSS as the «×» (`<label for=…>`); checked = chip shown struck-through/dimmed = «remove on send». Clicking again un-checks. Works without JS; no JS handler for chips.
- Nothing is sent and nothing is written into the textarea when «×» is clicked. Removal happens only when the user submits the form with non-empty text: `POST /` carries `remove_filter=<key>` per checked chip → `ChatService.handle(..., remove_filters=…)` (§ ChatService).
- No separate chips form, no `data-filters-compose`, no `data-remove-phrase`, no `убери фильтр «…»` text from the UI. The agent still receives only the user's plain text; the reduced `applied` reaches it through the existing `Current filters` injection.
- Clarify facet buttons (`data-append`, § Clarify button → text) are unchanged.

### Price list link (fix_006, local/dev QA)

- Config key `price_list_url` (external `http(s)://` URL, Google Sheets copy) in `config/web.yaml`; empty = no link.
- Header (every page via `base.html`): «Прайс» → `price_list_url` (`target="_blank"`, `rel="noopener noreferrer"`).
- No local file-serving route (user 2026-10-12). Whether to blank the URL on a public host → ticket `s3_1_deploy.md`.

### Console logging (fix_008)

- On app startup (`lifespan`) the app configures the **root** logger once: one stream handler to the current `sys.stderr`, format `%(asctime)s %(levelname)s %(name)s: %(message)s`, level from env `LOG_LEVEL` (default `INFO`; invalid value → `INFO` + a warning). Idempotent (named handler; repeated calls / reloads add no duplicates). uvicorn's own loggers (`uvicorn`, `uvicorn.error`, `uvicorn.access`) are not touched.
- No secrets in log lines (no API keys, no filter values in the removal log; conversation id truncated). File logging / rotation / JSON logs → ticket `s3_app_logging.md` (stage 3.1).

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
| Unknown trace_id (or `show_trace_panel: false`) | 404 | `{"detail":"not found"}` |
| Quota exhausted (3.1) | 429 | HTML chat page with banner / `{"detail":"…"}` |
| Foreign `Origin` / `Referer` on POST (3.1) | 403 | short text / `{"detail":"…"}` |
| JSON API disabled (3.1) | 404 | FastAPI default `{"detail":"Not Found"}` |
| Agent `status=error` | 200 | normal ChatTurnResult with error template (not 5xx) |
| Unhandled server fault | 500 | generic message; details in process log only |

## Stage 3.1 — public deploy

All rules apply to both chat entrypoints (`POST /` and, when enabled, `POST /v1/chat`); both go through `ChatService.handle`.

### Request quota (per IP, per day)

- **Unit = one user request** = the user's search from its first message until a result is shown (products, or an empty result), not LLM calls.
- `ChatService.handle(..., client_ip: str | None = None)`; quota object `DailyRequestQuota` (`src/api/quota.py`) injected into `ChatService` (clock injectable for tests). Key = `hmac_sha256(QUOTA_IP_SALT, ip).hexdigest()` + quota date (`datetime.now(ZoneInfo(quota_timezone)).date()`). Raw IP is never stored or logged. Counters of past dates are dropped on access. `client_ip` = `request.client.host` (real client IP behind Caddy via uvicorn `--proxy-headers`); `None` → key `"unknown"`.
- API-side session fields (in `_StoredSession`, **not** `SessionState`): `request_open: bool = False`, `clarify_streak: int = 0`.
- Per turn, under the session lock, after `EmptyTextError` and filter removals:
  1. `normalized == ""` (whitespace-only → agent `bad_input`): never charged; `request_open` and `clarify_streak` unchanged.
  2. else if `not request_open`: `quota.try_consume(key)`; false → raise `QuotaExceededError` **before** `handle_turn` (no LLM call, no history change). Disabled quota (`daily_requests_per_ip == 0`) always succeeds and stores nothing.
  3. after `handle_turn` (and after the loop cap below), update by the final reply:
     - `clarify` with reason `too_many` / `rephrase` → `request_open = True`;
     - `results` (incl. forced), `clarify` reason `empty`, `clarify` reason `forced`, refusals (`out_of_scope`, `category_unsupported`, `multiclass_unsupported`, `abuse_suspect`) → `request_open = False`;
     - `error` → `request_open = True` (the charge stays; the retry is free);
     - `bad_input` → unchanged.
- `ChatService.reset` drops the session → `request_open = False`, `clarify_streak = 0`.
- `remaining(client_ip) -> tuple[int, int] | None` (remaining, limit); `None` when the quota is disabled.
- HTTP: `QuotaExceededError` → `POST /`: chat page with banner «Лимит запросов на сегодня исчерпан ({limit}). Попробуйте завтра.» status 429 (no PRG); `POST /v1/chat`: 429 `{"detail": "<same text>"}`. Cookie handling as for other errors.
- Header counter: when `show_quota_counter` and the quota is enabled, the chat page context has `quota_status = {"remaining": N, "limit": M}` and `base.html` renders «Осталось запросов сегодня: N из M» in the header (guard `quota_status is defined and quota_status`, templates use StrictUndefined). Other pages (results table) show no counter. **Not** added to JSON.
- Salt: `QUOTA_IP_SALT` (`core.settings.Settings.quota_ip_salt`, env or `.env`) is optional. Empty → a random salt `secrets.token_hex(32)` is generated once per process at startup (counters live in memory and reset on restart anyway, so a per-process salt loses nothing). One INFO line «quota salt: generated» / «quota salt: from env», never the value. (User 2026-10-13: the server `.env` should not need a salt.)

### No-results loop cap (ticket `s3_1_no_results_cap.md`)

- After `handle_turn`: reply `clarify` (any reason) → `clarify_streak += 1`; any other status except `error` / `bad_input` → `clarify_streak = 0`. (`bad_input` must not reset the streak — otherwise whitespace messages would bypass the cap inside a free open request; deviation from the ticket, recorded there.)
- When `max_clarify_streak > 0` and the streak reaches it, the service replaces the reply (same `trace_id`; agent trace JSONL unchanged) and resets the streak to 0:
  - state category set → `find_product_ids(session, category, applied, availability_order=runtime.config.availability_order, limit=runtime.config.max_ids)`; total > 0 → `AgentReply(status="results", reason="forced", message=…, category, applied, count=total, products=[{"id": i}…], state=…)`, new state = previous state with `phase="classify"`, `clarify_used=False`, `count=total`, `ids=ids`, `options=[]` (category / applied kept — same as after a normal `results`). Message: «Уточнения не помогли сузить выбор. Показываю, что нашлось{in_category} по текущим фильтрам: {count} позиций.» (`in_category` = ` в категории «{label}»` or `""`).
  - no category, total 0, or `ValueError` / `SQLAlchemyError` from the query (logged) → `AgentReply(status="clarify", reason="forced", message="Не получилось подобрать товары по этим уточнениям. Начните, пожалуйста, новый запрос.", products=[], options=[])`, state reset to `SessionState(mode=<previous mode>)`.
  - one INFO log line `loop_cap forced conv=<8 chars> category=<slug> count=<n>` (no filter values).
- Cards / results table for the forced `results` follow the normal path (enrich, `maybe_store_results_table`). HTML shows `results / forced`.
- `handle_turn` and the eval runner are unaffected (D-028).

### Message length

- `max_message_chars` (default 250): `<textarea maxlength=…>`; `clarify_compose.js` truncates the composed text to the textarea `maxLength`; `ChatService.handle` cuts `normalized[:max_message_chars]` before anything else (no error, applies to both entrypoints and to `EmptyTextError` semantics unchanged).

### Results ownership and trace route

- `ResultsSnapshotStore.get(token, *, conversation_id)` returns the snapshot only when `snap.conversation_id == conversation_id`; `GET /results/{token}` passes the cookie id (no cookie → 404 page). Mismatch is indistinguishable from unknown/expired (same 404 page).
- `GET /v1/traces/{trace_id}` → 404 `{"detail": "not found"}` when `show_trace_panel` is false (route stays registered).

### POST origin check (CSRF)

- For every `POST` (`/`, `/session/reset`, `/v1/chat`, `/v1/session/reset`): if an `Origin` header is present (and not `"null"`) its host[:port] must equal the request `Host` header; else if `Referer` is present its netloc must equal `Host`; mismatch → 403 (`text/plain` «Запрос с другого сайта отклонён.» for HTML paths, `{"detail": …}` for `/v1/*`). Origin `"null"` → 403. Neither header → allowed (non-browser clients; quota still applies). Implemented once (middleware or dependency) — no per-route copies.

### Flags

- `openapi_enabled: false` → `FastAPI(docs_url=None, redoc_url=None, openapi_url=None)`.
- `json_api_enabled: false` → `POST /v1/chat`, `POST /v1/session/reset`, `GET /v1/hints` return 404 (`/health` and `/v1/traces/…` are not part of this flag).
- `cookie_secure: true` → `Secure` on every `conversation_id` Set-Cookie.

### Startup checks (CR-001 IMP-2, API part)

- In `lifespan`, before serving: `traces_dir.mkdir(parents=True, exist_ok=True)` and a probe write+delete of a temp file inside it; `OSError` → `RuntimeError("traces dir is not writable: …")`. Per-turn `write_trace` failures stay logged by the agent (agent-side `error` → ticket `s4_agent_cleanup_cr001`).
- Explicit `WEB_CONFIG_PATH` pointing to a missing file → fail fast (no silent defaults); unset → current behaviour (`config/web.yaml`, defaults if missing).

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
| `results_snapshot_max_rows` | max ids re-queried for the results table snapshot | `500` |
| `price_list_url` | external price-list link in the header (`http(s)://` only; `""` = off) | `""` in code; repo `web.yaml` = Google Sheets copy (user 2026-10-11) |
| `daily_requests_per_ip` | user requests per IP per day; `0` = unlimited (3.1) | `0` (`web.prod.yaml`: `20`) |
| `show_quota_counter` | header «Осталось запросов сегодня» — test mode (3.1) | `false` (`web.prod.yaml`: `true`) |
| `quota_timezone` | IANA zone of the quota day (3.1) | `Europe/Moscow` |
| `max_message_chars` | textarea `maxlength` + backend cut (3.1) | `250` |
| `max_clarify_streak` | `clarify` replies in a row before forced output; `0` = off (3.1) | `4` |
| `cookie_secure` | `Secure` flag on `conversation_id` (3.1) | `false` |
| `openapi_enabled` | `/docs`, `/redoc`, `/openapi.json` (3.1) | `true` (`web.prod.yaml`: `false`) |
| `json_api_enabled` | `POST /v1/chat`, `POST /v1/session/reset`, `GET /v1/hints` (3.1) | `true` (`web.prod.yaml`: `false`) |
No API keys in this file. File path: env `WEB_CONFIG_PATH` (default `config/web.yaml`; relative to the project root). Prod file: tracked `config/web.prod.yaml` (full key set, not a partial overlay).

## Success check

- Every public `AgentReply.status` reachable via TestClient + FakeLLM and rendered in HTML without exception.
- Clarify form submit equals typing the same string (same `handle_turn` path).
- Product ids in replies ⊂ DB; cards match ticket projection when available; missing ids → `not_found` placeholders, DB error → `unavailable` placeholders; never 500 / empty list for a missing card.
- Results table paginates the re-queried snapshot; on snapshot failure there is no token / link and the error is logged (no fallback rows).
- Trace endpoint returns the line for a turn just completed (when trace write succeeded).
- Reset clears agent state and history.

## Open points

- Cookie/session binding for traces/results and Secure/CSRF beyond loopback → specified in § Stage 3.1 — public deploy (closes at stage 3.1 TEST_PASS).
- Public e-shop / intranet hardening (auth, API keys for the JSON API, shared quota store) → ticket `drafts/tickets/s3_1_public_hardening.md`.
- Noscript clarify POST fallback → specified above (fix_006); closes when fix_006 is TEST_PASS.
- Price-list link on the public demo: kept (same Google Sheets URL in `web.prod.yaml`); blank it there if needed.
