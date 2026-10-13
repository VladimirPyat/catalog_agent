# Tester instructions — CR-001 fix_005 (API-only scope)

Status: **READY (rev 2026-10-13, API-only)** — replaces the 2026-10-11 Packs A/B/C version. Pair with `agent_docs/instructions/fix_005.md`.
Contract SSOT: `agent_docs/contracts/chat_api.md` § Card enrichment, § Results snapshot, § `db_price_range`, § Route modules.

Run mode: sandbox / offline (`-m "not live"`). No Playwright. No live LLM. No new deps.

## Scope and order

1. After `fix_005 C1 READY_FOR_TEST`: update the expected-red tests (list in `fix_005.md` § Tests expected to change), add `[FIX005-C1-*]` tests, run commit-1 commands.
2. After `fix_005 C2 READY_FOR_TEST`: add `[FIX005-routes]`, fix imports of moved helpers, run the full gate.
3. Write `agent_docs/reports/test_fix_005.md`; append `TEST_PASS` / `TEST_FAIL` to `agent_docs/progress/stage_3.md`.

New test file: `tests/web/test_web_fix005.py` (web + view-level). Unit-level cases for `cards_enrich` / `chat_view` may go there too (they need the api package only). Do **not** write tests for agent items (IMP-1/2/6, NICE-1/3) — out of scope.

Never edit `src/` / `config/`; do not weaken existing asserts. Rewrites of the expected-red tests must keep their intent (e.g. snapshot pagination still verified, now through stubbed seams).

Seams available (monkeypatch by module path): `api.chat_view.find_product_ids`, `api.chat_view.load_cards`, `api.chat_view.price_range`, `api.cards_enrich.cards_by_ids`, `api.chat_service.enrich_cards`. The default web runtime uses a `MagicMock` session factory (`tests/unit/agent_testlib.py`), so DB behaviour must be stubbed explicitly. Use `caplog` for log assertions (logger names `api.cards_enrich`, `api.chat_view`, `api.routes_chat` / moved module after C2 — assert on message + level, not on the logger name, so C2 does not break them).

---

## Commit 1 — error handling

### IMP-3 cards

| ID | Setup | Expect |
|---|---|---|
| `[FIX005-C1-cards-partial]` | `api.cards_enrich.cards_by_ids` stub: batch with id 102 → `LookupError("missing product ids: [102]")`; single-id calls → card for 101 / 103, `LookupError` for 102. Results turn with ids `[101, 102, 103]` | JSON 200; `cards` length 3, order 101, 102, 103; `cards[1] == {"id": 102, "placeholder": "not_found"}`; others real cards (no `placeholder` key); warning log mentions 102 |
| `[FIX005-C1-cards-missing-html]` | same stub, HTML `POST /` → `GET /` | 200; page has «карточка не найдена» and «Товар #102»; real card names present; no 500 |
| `[FIX005-C1-cards-db-error]` | `cards_by_ids` stub raises `sqlalchemy.exc.OperationalError("x", {}, Exception())` | JSON 200; every card `{"id": i, "placeholder": "unavailable"}`; HTML shows «карточка недоступна»; `caplog` has an ERROR record with `exc_info` mentioning the ids |
| `[FIX005-C1-cards-unexpected]` | `cards_by_ids` stub raises `RuntimeError` (direct call `enrich_cards(factory, [1])`) | `RuntimeError` propagates (not swallowed into `[]` / placeholders) |
| `[FIX005-C1-cards-empty]` | `enrich_cards(factory, [])` / `load_cards(factory, [])` | `[]`, stub not called |
| `[FIX005-C1-cards-load-db-raises]` | `load_cards` with DB-error stub | `SQLAlchemyError` propagates from `load_cards` (only `enrich_cards` converts it) |
| `[FIX005-C1-no-broad-except]` | source check | `except Exception` absent in `src/api/cards_enrich.py` and `src/api/chat_view.py` |

### IMP-4 snapshot

Use a results turn whose `count` warrants a table (`count > results_table_min_count`, see `test_web_003_results_table`).

| ID | Setup | Expect |
|---|---|---|
| `[FIX005-C1-snap-ok]` | stub `find_product_ids` → `(25, ids)`; `load_cards` → real-looking cards | token present; `/results/{token}` paginates (existing WEB-004 style) |
| `[FIX005-C1-snap-db-fail]` | `find_product_ids` raises `OperationalError` | turn 200, status `results`; **no** `results_token` on any message; chat page has no «Открыть все» link (still «показано N из M» when applicable); ERROR log record with exc_info; results store empty (inject `ResultsSnapshotStore` and check it has no entries / no token resolves) |
| `[FIX005-C1-snap-cards-fail]` | `find_product_ids` ok, `load_cards` raises `OperationalError` | same as db-fail (no token, error logged) — no rows built from chat cards |
| `[FIX005-C1-snap-value-error]` | `find_product_ids` raises `ValueError` | same as db-fail |
| `[FIX005-C1-snap-no-ids]` | `find_product_ids` → `(25, [])` | no token; warning logged |
| `[FIX005-C1-snap-unit]` | direct `load_results_snapshot_rows(...)` for the failure cases above | returns `None`; signature has no `fallback_cards` / `fallback_products` (`inspect.signature`) |
| `[FIX005-C1-snap-placeholder-row]` | `load_cards` returns one `not_found` placeholder among cards | row name `Товар #<id> — карточка не найдена`; table renders 200 |

### IMP-5 `db_price_range`

Call `api.chat_view.db_price_range` directly with a stubbed `price_range` and a dummy session factory (context manager).

| ID | Setup | Expect |
|---|---|---|
| `[FIX005-C1-price-fallback]` | stub: with non-empty filters → `ValueError`; with `{}` → `(100, 200)` | returns `(100, 200)`; INFO record about filters rejected; no ERROR record |
| `[FIX005-C1-price-db-error]` | stub raises `OperationalError` on the first attempt | returns `None`; ERROR record with exc_info; stub called **once** (no retry with `{}`) |
| `[FIX005-C1-price-unexpected]` | stub raises `RuntimeError` | propagates |
| `[FIX005-C1-price-status-line]` | HTML clarify turn with price stub raising `OperationalError` | page 200; status line present without «по цене» |

### NICE-5 availability order

| ID | Setup | Expect |
|---|---|---|
| `[FIX005-C1-order-from-config]` | runtime with `AgentConfig(availability_order=["out_of_stock", "in_stock", "on_order"])` (or monkeypatch `app.state.runtime.config`); spy on `api.chat_view.find_product_ids` | spy receives exactly that order (as list) |
| `[FIX005-C1-order-required]` | `inspect.signature(load_results_snapshot_rows)` | `availability_order` has no default |
| `[FIX005-C1-order-no-literal]` | source check | no `"in_stock", "on_order"` literal in `src/api/` |

### Commands (commit 1)

```bash
source scripts/dev/env.sh
uv run --locked pytest tests/web -q
uv run --locked pytest tests/web/test_web_fix005.py -q
uv run --locked ruff check tests/
scripts/dev/check.sh
```

---

## Commit 2 — NICE-2 split + IMP-9

| ID | Expect |
|---|---|
| `[FIX005-routes]` | `create_app(...)` (test runtime); collect `{(r.path, frozenset(r.methods), r.name) for r in app.routes if isinstance(r, fastapi.routing.APIRoute)}` == the frozen table below; static mount `/static` still present |
| `[FIX005-routes-modules]` | `api.routes_chat` exposes `router` only (no endpoint functions defined in it); `api.routes_html`, `api.routes_json`, `api.routes_results` each define their routes (check `r.endpoint.__module__`) |
| `[FIX005-docstrings]` | for the public functions/classes listed in `fix_005.md` § IMP-9 and the new modules: `__doc__` non-empty and contains Cyrillic (`re.search("[А-Яа-яЁё]", doc)`) |
| `[FIX005-behaviour]` | full `tests/web` green with no assertion changes except import paths of moved helpers (e.g. `test_web_003_card_price`: `format_price_rub` from `api.chat_view`) |

Frozen route table:

| Path | Methods | Name |
|---|---|---|
| `/health` | GET | `health` |
| `/` | GET | `chat_get` |
| `/` | POST | `chat_post` |
| `/v1/chat` | POST | `chat_json` |
| `/v1/session/reset` | POST | `session_reset` |
| `/session/reset` | POST | `session_reset_html` |
| `/v1/hints` | GET | `hints` |
| `/v1/traces/{trace_id}` | GET | `get_trace` |
| `/results/{token}` | GET | `results_table` |

Write `[FIX005-routes]` against commit 1 code first (it must pass before the split too), then re-run after C2.

### Commands (commit 2 / final gate)

```bash
source scripts/dev/env.sh
uv run --locked pytest tests/web -q
uv run --locked ruff check tests/
scripts/dev/check.sh
git diff --stat -- src/agent src/llm src/catalog config
```

The last command must be empty for the whole fix.

## Report

`agent_docs/reports/test_fix_005.md`: sections C1 / C2; per test ID pass/fail; list of rewritten pre-existing tests with one-line reason each (no weakened asserts); commands with exit codes; residual risks (e.g. `ValueError` from a broken `config/cards.yaml` still propagates → 500 by design). Progress line in `agent_docs/progress/stage_3.md`: `fix_005 TEST_PASS` / `TEST_FAIL` + report path.

## Out of scope

Agent items (ticket `s4_agent_cleanup_cr001.md`), IMP-2 (stage 3.1), IMP-7 / NICE-4 (deploy), live tests, HITL (user-run, `manuals/manual_testing.md` § Карточки).
