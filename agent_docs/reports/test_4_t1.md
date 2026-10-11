# Test report — S4 T1 catalog product lookups (Part A)

Date: 2026-10-11 · Ticket: `agent_docs/drafts/tickets/s4_product_lookup.md` · Code: `src/catalog/lookup.py` · Verdict: **PASS**

## Scope

Integration tests for `skus_by_ids` / `products_by_ids` on the real imported DB fixture (`tests/integration/conftest.py` + `catalog_testlib`). Offline only; no production code changes.

Files added: `tests/integration/test_catalog_lookup.py`.

## Cases

| ID | Result | Notes |
|---|---|---|
| LOOKUP-1 | pass | `get_products` with `gpu_model=RTX 5060 Ti`, `brand=MSI` → `skus_by_ids` equals CSV `source_id` set (includes anchor `117290`); order matches input ids |
| LOOKUP-2 | pass | Order + duplicates preserved for both functions; `[]` → `[]` |
| LOOKUP-3a | pass | Unknown id `10**9` → `LookupError` naming it (alone and mixed with a known id) |
| LOOKUP-3b | pass | Soft-deleted product → `LookupError`; session rolled back so shared fixture stays clean |
| LOOKUP-4 | pass | One product per category (`cpu`…`storage`): `source_id`, `name`, `price` string, `availability`, `model_code` match CSV; attributes match non-empty CSV cells (`num` as float) |
| LOOKUP-5 | pass | All 347 storage ids in one call; SKUs and product list order preserved |
| LOOKUP-5b | pass | All 999 catalog ids (>500) exercise two IN chunks; no drops |

## Gates

| Command | Exit | Result |
|---|---|---|
| `uv run --locked pytest tests/integration/test_catalog_lookup.py -q` | 0 | 12 passed |
| `uv run --locked ruff check tests/integration/test_catalog_lookup.py` | 0 | All checks passed |
| `scripts/dev/check.sh` | 0 | ruff OK; mypy 39 files OK; bandit OK; **462 passed**, 24 deselected (live) |

## Defects

None.

## Next

- Ticket Part A → **TEST_PASS**. @Planner may add «Non-tool lookups» to `tools_api.md` (open point from ticket).
- Eval harness can switch from temporary `dev/eval/idmap.py` joins to `src/catalog/lookup.py` when ready.
- Part B (HTTP/UI cards) remains out of scope (S3 tickets).
