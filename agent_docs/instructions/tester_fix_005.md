# Tester instructions — CR-001 fix_005

Status: **READY** (2026-10-11). Pair with `agent_docs/instructions/fix_005.md`.
Contracts (already updated by Planner — treat as SSOT): `agent_reply`, `tools_api`, `llm_engine`, `chat_api`.

Run mode: sandbox / offline (`scripts/dev/test.sh` or `uv run --locked pytest … -m "not live"`). No Playwright. No live LLM for this gate.

## Recommended order

1. **Now (parallel with Coder Pack A):** add/adjust **Pack A** unit tests (retries, error reset, availability_order, OptionItem gone).
2. **Before or with Pack B implementation:** patch **Pack B** web/agent tests that still expect `find_product_ids` soft-fallback / re-query snapshot — otherwise Coder B cannot go green.
3. After Pack B READY_FOR_TEST: run Pack B commands; fix only `tests/` if expectations drift.
4. After Pack C READY_FOR_TEST: enrich/price_range/view tests + **full** `scripts/dev/check.sh`.
5. Write `agent_docs/reports/test_fix_005.md` (or sectioned updates) and mark VERIFIED / FAIL; append progress on `stage_3.md`.

Do **not** weaken production asserts to match old soft-fail behaviour.

---

## Pack A — unit focus

| Case | Expect |
|---|---|
| A1 error reset | Forced orchestrator failure / parse exhaustion → `status=error` and `reply.state` has cleared search fields (`category` null, empty applied/ids, etc.) |
| A2 trace OSError | Monkeypatch `write_trace` → `OSError`; reply `status=error` (not results/clarify with orphan `trace_id`) |
| A3 availability_order | `ToolContext.availability_order` reaches executor/`get_products` (order differs from default when config overridden in test) |
| A4 retries | New `tests/unit/test_llm_client_retries.py` (or extend existing): mock OpenAI client — 429/5xx/conn retry; **400 retries**; 401/403/geo fail-fast (single attempt) |
| A5 OptionItem | `OptionItem` not importable / not in `agent.models` public surface |

### Commands (Pack A)

```bash
source scripts/dev/env.sh
uv run --locked pytest tests/unit/test_agent_orchestrator.py tests/unit/test_agent_policy.py tests/unit/test_agent_config.py tests/unit/test_llm_client_retries.py -q
# Catalog tools unit module name as in tree, e.g.:
uv run --locked pytest tests/unit/ -q -k "tools or get_products or availability"
```

Mark Pack A verified in the report when those pass; Coder may proceed to B.

---

## Pack B — expectation realignment (critical)

**Old behaviour (BUG-004):** `load_results_snapshot_rows` re-queries via `find_product_ids` and soft-falls back to chat cards.

**New behaviour (contracts):** snapshot rows from **stored full ids**; no soft re-query fallback; agent expand/fetch failure → `error`.

| Case | Expect |
|---|---|
| B1 snapshot pagination | Keep WEB-004-style multi-page results, but drive ids from session/agent full list (monkeypatch agent/runtime fetch or seed `SessionState.ids`), **not** `find_product_ids` fallback |
| B2 no soft-fallback | If full ids missing / fetch forced to fail → turn `error` or no dishonest table; do not assert truncated card fallback while `count` stays large |
| B3 compact state | JSON `reply.state` after results does not contain hundreds of ids (≤ `max_ids` or omitted) while table still paginates from store |
| B4 chat caps | Chat cards still ≤ `max_results`; `products` ≤ `max_ids` |
| B5 NICE-5 | No hardcoded `["in_stock", "on_order", "out_of_stock"]` literal required in chat_view tests — order from agent config |

Update `tests/web/test_web_chat.py` (WEB-004-snapshot and any monkeypatch of `find_product_ids`) **before or with** Coder Pack B.

### Commands (Pack B)

```bash
source scripts/dev/env.sh
uv run --locked pytest tests/web/test_web_chat.py -q
uv run --locked pytest tests/unit/test_agent_orchestrator.py -q -k "deliver or products or ensure or results"
```

---

## Pack C — enrich / price / structure

| Case | Expect |
|---|---|
| C1 partial cards | Mix of existing + missing ids → HTTP 200; found cards present; missing show «карточка не найдена» (or agreed placeholder field); **not** empty `cards=[]` for the whole batch |
| C2 ImportError | Soft placeholders «карточка недоступна»; not 500 |
| C3 unexpected enrich error | DB/programming error propagates / turn fails — not silent `[]` |
| C4 db_price_range | Expected validation → omit bounds; unexpected → exception log path covered by unit if practical |
| C5 routes thin | Behavioural web suite still green after extract (no new public URL required) |

### Commands (Pack C + full gate)

```bash
source scripts/dev/env.sh
uv run --locked pytest tests/web/ -q
uv run --locked pytest tests/unit/ -q -k "enrich or cards or price_range"
scripts/dev/check.sh
```

If `check.sh` fails only on known Stage 4 `dev/eval/report.py` mypy, document EXIT code and that S1–S3 `src/` + this fix’s tests are green.

---

## Report / VERIFIED

- Write `agent_docs/reports/test_fix_005.md` with Pack A/B/C sections, commands, EXIT codes, and residual risks.
- Append to `agent_docs/progress/stage_3.md`: `TEST_PASS` / `TEST_FAIL` for fix_005.
- On full pass: note CR-001 fix packs VERIFIED (IMPORTANT items in scope closed; deferred tickets remain open).

## Out of scope

- IMP-7 / NICE-4 / IMP-8 tickets.
- Live provider tests.
- Changing `src/` to force green — report for @Coder.

## Final regression (added 2026-10-12, @Planner)

After Pack C, also run the deferred scope 2 of `s3_clarify_noscript_and_ui.md` on top of fix_006: status line, «Уже учтено» chips (+ cancel «×»), chat card cap, results-table link + pagination, enrich placeholders — `tests/web/` green incl. `[WEB-006-*]`, plus the matching HITL lines in `manuals/manual_testing.md` if the user runs HITL.
