# Test report — fix_005 (CR-001, API-only scope)

Verdict: **TEST_PASS**
Date: 2026-10-13. Spec: `agent_docs/instructions/tester_fix_005.md` (rev 2026-10-13, API-only). Contract: `agent_docs/contracts/chat_api.md` § Card enrichment, § Results snapshot, § `db_price_range`, § Route modules.
Code under test: working tree (uncommitted) after `fix_005 C1+C2 READY_FOR_TEST`. Offline only (FakeLLM + MagicMock session factory + monkeypatched seams). No `src/` / `config/` edits by @Tester.

## Files

- New: `tests/web/test_web_fix005.py` (30 tests).
- Reviewed (rewritten by @Coder, see § Rewritten pre-existing tests): `tests/web/test_web_chat.py`.

## Commit 1 — error handling

| Test ID | Test(s) | Result |
|---|---|---|
| `[FIX005-C1-cards-partial]` | `test_fix005_cards_partial`, `test_fix005_cards_load_all_found_single_batch` | PASS — JSON 200, cards 101/102/103 in order, `cards[1] == {"id":102,"placeholder":"not_found"}`, others real (no `placeholder`), WARNING mentions 102; all-found → one batch call |
| `[FIX005-C1-cards-missing-html]` | `test_fix005_cards_missing_html` | PASS — PRG 303 → 200, «карточка не найдена», «Товар #102», real names present |
| `[FIX005-C1-cards-db-error]` | `test_fix005_cards_db_error` | PASS — JSON every card `unavailable`; HTML «карточка недоступна» ×2; ERROR record with `exc_info` mentioning ids |
| `[FIX005-C1-cards-unexpected]` | `test_fix005_cards_unexpected`, `test_fix005_cards_value_error_propagates` | PASS — `RuntimeError` and `ValueError` propagate from `enrich_cards` |
| `[FIX005-C1-cards-empty]` | `test_fix005_cards_empty` | PASS — `[]`, stub and session factory not called |
| `[FIX005-C1-cards-load-db-raises]` | `test_fix005_cards_load_db_raises` | PASS — `SQLAlchemyError` propagates from `load_cards` |
| `[FIX005-C1-no-broad-except]` | `test_fix005_no_broad_except` | PASS — no `except Exception` / bare `except:` in `cards_enrich.py`, `chat_view.py` (also `rg` over all `src/api` → empty) |
| `[FIX005-C1-snap-ok]` | `test_fix005_snap_ok` | PASS — token, «Открыть все 8 в таблице» link, 8 rows (`limit=min(count, max_rows)`), pages 1/3 by `results_table_page_size=3` |
| `[FIX005-C1-snap-db-fail]` | `test_fix005_snap_failure_no_token[find_db_error]` | PASS — status `results`, no `results_token`, no link / `/results/`, «показано 5 из 8» kept, ERROR + exc_info, injected `ResultsSnapshotStore` empty, log has no filter values |
| `[FIX005-C1-snap-cards-fail]` | `test_fix005_snap_failure_no_token[cards_db_error]` | PASS — same; `load_cards` called once with the re-queried ids (no rows from chat cards) |
| `[FIX005-C1-snap-value-error]` | `test_fix005_snap_failure_no_token[find_value_error]` | PASS — same |
| `[FIX005-C1-snap-no-ids]` | `test_fix005_snap_no_ids` | PASS — no token, WARNING «no ids» |
| `[FIX005-C1-snap-unit]` | `test_fix005_snap_unit`, `test_fix005_snap_unexpected_propagates`, `test_fix005_snap_limit_min_count_max_rows` | PASS — every failure (DB/ValueError in find, DB in load_cards, no ids, no category, count 0) → `None`; no `fallback_*` params; `RuntimeError` propagates; limit = `min(count, max_rows)` |
| `[FIX005-C1-snap-placeholder-row]` | `test_fix005_snap_placeholder_row`, `test_fix005_rows_from_cards_placeholders` | PASS — «Товар #2 — карточка не найдена» in table (200); row shape for `not_found` / `unavailable` |
| `[FIX005-C1-price-fallback]` | `test_fix005_price_fallback` | PASS — `(100, 200)`, attempts `[filters, {}]`, INFO «filters rejected», no ERROR |
| `[FIX005-C1-price-db-error]` | `test_fix005_price_db_error` | PASS — `None`, ERROR + exc_info, one call (no retry) |
| `[FIX005-C1-price-unexpected]` | `test_fix005_price_unexpected` | PASS — `RuntimeError` propagates |
| `[FIX005-C1-price-status-line]` | `test_fix005_price_status_line`, `test_fix005_price_status_line_ok` (control) | PASS — 200, «Найдено 47 товаров…» without «по цене»; control shows «по цене от 12 000 до 89 999 ₽» |
| `[FIX005-C1-order-from-config]` | `test_fix005_order_from_config` | PASS — spy got exactly `["out_of_stock","in_stock","on_order"]` (list) from `AgentConfig` |
| `[FIX005-C1-order-required]` | `test_fix005_order_required` | PASS — keyword-only, no default |
| `[FIX005-C1-order-no-literal]` | `test_fix005_order_no_literal` | PASS — no `"in_stock", "on_order"` literal in `src/api/*.py` |

## Commit 2 — NICE-2 split + IMP-9

| Test ID | Test(s) | Result |
|---|---|---|
| `[FIX005-routes]` | `test_fix005_routes` | PASS — 9 `APIRoute`s (enumerated via `effective_route_contexts()` of the FastAPI 0.142 lazy included router) == frozen table; `/static` mount present. Also verified by an ad-hoc probe against `git archive HEAD src` (pre-fix tree): same 9-route table and same `response_class` per route |
| `[FIX005-routes-modules]` | `test_fix005_routes_modules` | PASS — `api.routes_chat` defines no functions, exposes `router`; endpoints in `routes_html` (chat_get/chat_post/session_reset_html), `routes_json` (health/chat_json/session_reset/hints), `routes_results` (results_table/get_trace) |
| `[FIX005-docstrings]` | `test_fix005_docstrings` | PASS — 71 targets (module + public functions/classes of the 7 new/aggregator modules, `chat_view`, `cards_enrich`, `results_store` incl. `put`/`get`, `ChatService.set_results_token/reset/get_messages/get_hints`, all public `MemorySessionStore` methods) have non-empty Cyrillic docstrings |
| `[FIX005-behaviour]` | full `tests/web` | PASS — 119 passed (89 pre-existing + 30 new); only the import path change in `test_web_003_card_price` beyond the C1 rewrites |

## Rewritten pre-existing tests (by @Coder, reviewed — none weakened)

| Test (`tests/web/test_web_chat.py`) | Change | Review |
|---|---|---|
| `test_web_json_results` | `cards == []` → two `not_found` placeholders | Stricter; matches § Card enrichment (one entry per id, unknown id → `not_found`) |
| `test_web_003_results_table` | stubs `api.chat_view.find_product_ids` / `load_cards` via `_stub_results_snapshot` | Intent kept: token, link, table, pagination, 404 all still asserted; stub needed because the MagicMock DB now correctly yields no snapshot |
| `test_web_003_results_ttl` | same stub | Intent kept: TTL expiry → 404 |
| `test_web_004_results_snapshot_pagination` | seam `api.chat_view.enrich_cards` → `api.chat_view.load_cards` | Seam rename only; >20 rows / 3 pages still asserted |
| `test_web_003_card_price` | import `format_price_rub` from `api.chat_view` (was `api.routes_chat`) | Import path only (helper moved in C2, no re-export by design) |

## Commands

| Command | Exit |
|---|---|
| `uv run --locked pytest tests/web -q` (baseline, before new tests) | 0 (89 passed) |
| `uv run --locked pytest tests/web/test_web_fix005.py -q` | 0 (30 passed) |
| `uv run --locked pytest tests/web -q` | 0 (119 passed) |
| `uv run --locked ruff check tests/` | 0 |
| `scripts/dev/check.sh` (ruff + mypy + bandit + offline tests) | 0 (701 passed, 24 deselected; mypy clean on 69 files; bandit only pre-existing `nosec` warnings in `dev/eval/oracle.py`) |
| `git diff --stat -- src/agent src/llm src/catalog config` | empty |

## Defects

None.

## Residual risks / observations

- By design: `ValueError` from a broken `config/cards.yaml` (or any non-`SQLAlchemyError`) in chat card loading propagates → generic 500. In the snapshot path the same `ValueError` is caught and only removes the table link (contract: «`ValueError` from the re-query or card load»).
- OBS-005-1 (low, perf): one missing id makes `load_cards` fall back to N single-id `cards_by_ids` calls (N ≤ `max_results` for chat, ≤ `results_snapshot_max_rows` for the table). Acceptable for MVP sizes; worth a batched lookup if the snapshot max grows.
- OBS-005-2 (low, typing): `http_common.session_factory` / `taxonomy` / `agent_config` return `Any`; a renamed `AgentConfig.availability_order` would only fail at runtime (covered by `[FIX005-C1-order-from-config]`).
- Tests use the MagicMock session factory + stubbed seams; real-DB behaviour of placeholders / snapshot failure is HITL (`manuals/manual_testing.md` § Карточки, user-run, not executed here).

## Next

User HITL (§ Карточки) → commits C1 / C2 (+ `tests/web/test_web_fix005.py`, `tests/web/test_web_chat.py`).
