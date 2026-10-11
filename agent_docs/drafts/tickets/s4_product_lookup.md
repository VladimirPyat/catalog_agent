# Ticket: catalog product lookups (`skus_by_ids`, `products_by_ids`)

Status: **DEFERRED** (2026-10-11) — user: wait for further backend changes in stage 3 before launching. Draft kept for later. Origin: S4 answers Q2/Q3.
Interim: S4 harness uses temporary id→SKU / product-row joins in `dev/eval/idmap.py` (not `src/catalog/lookup.py`). Replace when this ticket lands.
Consumer: S4 eval harness (`dev/eval`), later S3 product cards / lookup endpoint.
Run mode: sandbox is enough (offline, no network, no new dependencies).

## Why

The agent never sees product ids; it sees only counts. Ids found by `get_products` are kept in code (`SessionState.ids`, `AgentReply.products`). Eval needs, for a list of internal ids:
- the shop SKU (`products.source_id`) — machine comparison with the SQL oracle;
- the full product line (name, price, availability, attributes) — human review of what was found.

No such function exists today. These are plain code functions, not LLM tools: `tool_schemas`, `run_tool`, prompts, `config/agent.yaml` and the agent are unchanged, so the S2 agent snapshot (D-028) stays valid (user decision Q3).

## Part A — functions (required for S4)

File: `src/catalog/lookup.py` (new). Docstrings in Russian, code comments in English (invariants).

```python
def skus_by_ids(session: Session, ids: Sequence[int]) -> list[str]
def products_by_ids(session: Session, ids: Sequence[int]) -> list[dict[str, Any]]
```

Rules (both):
- Output order = input order; duplicates in input → duplicates in output.
- Empty input → `[]` without a query.
- Unknown id or soft-deleted product (`is_deleted = true`) → `LookupError` listing the missing ids (ids come only from the executor, so a miss is a data fault, not a user error).
- Single query (`WHERE id IN …`, chunked by 500 for SQLite variable limits), no N+1; values loaded with `selectinload`.
- Read-only.

`products_by_ids` item (JSON-serialisable, key order as listed):

```json
{"id": 412, "source_id": "117290", "category": "gpu", "name": "Видеокарта …", "model_code": "…",
 "price": "54999.00", "availability": "in_stock",
 "attributes": {"brand": "MSI", "gpu_model": "RTX 5060 Ti", "vram": 16.0}}
```

- `price` = string with 2 decimals (no float rounding of `Numeric`).
- `attributes` = all attribute values of the product (incl. card-only, `agent_filterable = false`), key → `value_num` for `num`, bool for `bool`, else `value_str`; missing values omitted; keys sorted by attribute id.

Contract: add a section «Non-tool lookups» to `agent_docs/contracts/tools_api.md` is done by @Planner after TEST_PASS (open point already noted). @Coder updates `manuals/architecture.md` (module list of `src/catalog/`).

Acceptance:
- `scripts/dev/check.sh` green (ruff, mypy, bandit, offline tests).
- No change in `src/agent/`, `src/llm/`, prompts, `config/`, `tool_schemas`, `run_tool`.

## Part A — tests (@Tester)

`tests/integration/test_catalog_lookup.py` on the real imported DB (fixture as in `tests/integration/conftest.py`):
- ids from `get_products` for a known filter (e.g. `gpu_model = RTX 5060 Ti`, `brand = MSI`, anchor `117290`) → `skus_by_ids` equals the `source_id` of the same rows in `data/catalog_ready/gpu.csv`.
- Order and duplicates preserved; empty list → `[]`.
- Unknown id → `LookupError` naming it; soft-deleted product → `LookupError`.
- `products_by_ids` on one product per category: `source_id`, `name`, `price` string, `availability` equal to the CSV row; attribute values equal the CSV cells (num compared as float).
- Large input (all ids of storage, > 300) works in one call (chunking).

## Part B — HTTP / UI (S3, not part of this ticket's acceptance)

- UI cards: ticket `s3_catalog_cards.md` (`cards_by_ids` over `products_by_ids` + `config/cards.yaml`).
- Optional raw lookup route `POST /v1/products/lookup` — only if still useful after cards; belongs to S3 `coder_3` / `chat_api`, not this ticket. Do not create `src/api/` here.

## Progress

On completion append to `agent_docs/progress/stage_4.md`: `T1_READY_FOR_TEST` (@Coder) and `T1_TEST_PASS` / `T1_TEST_FAIL` (@Tester), report in `agent_docs/reports/test_4_t1.md`.
