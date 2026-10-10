# Tester instructions — Stage 1 (query tools without LLM)

Status: INSTRUCTIONS_READY (2026-10-09). Start when `agent_docs/progress/stage_1.md` has `READY_FOR_TEST — S1`. Plan → `agent_docs/plans/stage_1.md`. Contracts → `agent_docs/contracts/tools_api.md`, `agent_docs/contracts/taxonomy.md` § S1 additions. Run mode: default sandbox (all tests offline).

## Context

@Coder built (`agent_docs/instructions/coder_1.md`): `src/catalog/filters.py` (`get_all_filters`, `refresh_filters`, `category_list`, `CatalogDataError`), validator additions in `src/catalog/taxonomy.py` (`ops`, price, `suggest`), `src/catalog/query.py` (price, `value_counts`, `price_range`, `find_product_ids`), `src/catalog/schemas.py`, `src/catalog/executor.py` (4 tools), `src/catalog/tools.py` (`ToolContext`, `run_tool`, `tool_schemas`); `dev/catalog_build/taxonomy_build.py` now writes `get_all_filters` output.

Rules (as in S0):
- Real data: tracked `data/catalog_ready/*.csv` + `config/categories/*`; reuse `tests/integration/conftest.py` (`engine`, `session`, `tax_dir`, `tax`) and `catalog_testlib.py` (oracle helpers). Add a session fixture `ctx` = `ToolContext(sessionmaker(engine), refresh_filters(session))`.
- Never touch `data/db/catalog.db` or `data/taxonomy/`.
- Oracle = plain `csv` reading of `data/catalog_ready/<slug>.csv` (price column `price`, availability column `availability`); expected ids: map oracle `source_id`s to DB ids with one `select(Product.id, Product.source_id)` — never via the code under test.
- All tool calls in integration tests go through `run_tool` (the path the agent and eval use).

Write scope: `tests/unit/`, `tests/integration/`, `tests/fixtures/` (if needed); report `agent_docs/reports/test_1.md`; progress line. Do not edit `src/`, `dev/`, `config/`.

## Update S0 tests (shape change, not weakening)

- TAX-2: `attributes` keys = YAML agent keys in order **plus `price` last**.
- TAX-3 / TAX-4 / TAX-5: skip `price` (no `values`); add [TAX-7] below. Every other assertion unchanged.
- VAL-*: hand-built `TaxAttribute`s get `ops`; VAL-3 allowed ops now come from `ops`.
Record each changed assertion in the report.

## Test cases

### `tests/integration/test_filters.py`

- [FLT-1] `get_all_filters(session)` == `json.loads(taxonomy.json)` written by `write_taxonomy(build_taxonomy(session), tmp)` (snapshot = runtime output); `refresh_filters` returns a `Taxonomy`.
- [FLT-2] Every category ends with `price`: `ops == ["$gte", "$lte"]`, `values == []`, `unit == "RUB"`, `range` = oracle min/max price of the category's CSV; integral prices are JSON ints.
- [FLT-3] `ops` per type: `num` → 4 ops, others → `$eq`, `$in`.
- [FLT-4] `category_list` → 5 entries (slug order), `product_count` = CSV rows.
- [TAX-7] No YAML read at runtime: `get_all_filters` works with `CATEGORIES_DIR` pointing to an empty tmp dir (monkeypatch) — or simply assert `src/catalog/filters.py` does not import `dev` / `yaml` (static check).

### `tests/unit/test_validator_s1.py` (session taxonomy or a small hand-built one)

- [VS-1] `price {$lte: 13000}` and `{$gte: 5000, $lte: 20000}` → ok, floats; `price {$eq: 5000}` → `bad_op` (allowed `["$gte", "$lte"]`); `price {$lte: -1}` → `bad_type`; `price {$lte: "дёшево"}` → `bad_type`.
- [VS-2] `suggest` on `unknown_value`: gpu `gpu_model "5070"` → suggest contains `"RTX 5070"` and has ≤ 3 items; `"RTX 5070"` and `"RTX 5070 Ti"` both reachable via `$in` (ok).
- [VS-3] `suggest` on `unknown_key`: gpu key `"память"` → `vram` in suggest (via `key_alt`); nonsense key `"zzz"` → `suggest == []`.
- [VS-4] Other reasons → `suggest == []`; validator never raises on garbage (reuse VAL-7 inputs with price).

### `tests/integration/test_tools.py` — via `run_tool`

- [TL-filters] `filters_by_category {category: gpu}` → `ok`, filters = gpu attributes of `get_all_filters` incl. `price`; unknown category → `invalid`, allowed = slugs.
- [TL-ops] Parametrized scenarios, each: `search_with_filters.count` == len(oracle) and `get_products.ids` set == oracle ids:
  - cpu `{socket: AM5, cores: {$gte: 8}}`; gpu `{gpu_model: {$in: ["RTX 5070", "RTX 5070 Ti"]}}` (count 16); gpu `{gpu_vendor: AMD, vram: {$gte: 16}}`;
  - motherboard `{socket: AM4, memory_type: DDR4, price: {$lte: 13000}}` (real query overclockers-2); ram `{memory_type: DDR4, frequency: 3200, capacity: 16}` (vk-2); storage `{storage_type: SSD, form_factor: M.2, capacity: 1000}`; gpu `{gpu_model: "GT 1030"}` (dns-4);
  - price only: storage `{price: {$gte: 5000, $lte: 10000}}`; empty filters `{}` → count = category rows.
- [TL-status] `found` (above); `empty`: gpu `{gpu_model: "GT 210", vram: {$gte: 16}}` → `search` `empty` + `get_products` `not_found`, `ids == []`; `invalid`: unknown key / value / op → `errors` with `allowed` + `suggest`, `count: null` (amendment 1 below).
- [TL-applied] `applied` = normalised filters (`"rtx 5070"` → `"RTX 5070"`, numbers float).
- [TL-options] gpu `{gpu_model: "RTX 5070"}` → `get_options` default keys exclude `gpu_model` and `price`, include `brand` with counts == oracle; keys with < 2 distinct values in the subset omitted (e.g. `gpu_vendor`); `keys: ["price"]` → range == oracle min/max, `values == []`; `keys: ["gpu_model"]` with `gpu_model` filtered → facet counts over the other filters (== oracle); num key → all values ascending + range; unknown key in `keys` → `invalid`.
- [TL-order] `get_products` order on a mixed-availability scenario (e.g. motherboard `{socket: AM5}`): oracle-sorted by (availability rank in_stock < on_order < out_of_stock, price, id) == returned list; `limit: 3` → first 3 of that list, `truncated: true`, `count` unchanged.
- [TL-ids] All returned ids exist in `products` and are not deleted; result JSON-serialisable (`json.dumps`).
- [TL-determinism] The same call twice → identical `json.dumps(..., sort_keys=False)`.
- [TL-bad-input] `run_tool` never raises: unknown tool → `unknown_tool`; args `"{not json"` → `bad_json`; `limit: 0`, `filters: []`, extra arg → `bad_arg`; `args` as a JSON string works like a dict.

### `tests/unit/test_tool_schemas.py`

- [TS-1] `tool_schemas(tax)` → one tool `filters_by_category`, category enum = 5 slugs; OpenAI shape `{"type": "function", "function": {name, description, parameters}}`.
- [TS-2] `tool_schemas(tax, "gpu")` → 3 tools; `filters.properties` keys = gpu agent keys + `price`; `additionalProperties: false` at filters and op level; `$eq` enum of `gpu_model` == taxonomy values; `price` has only `$gte` / `$lte` with `minimum: 0`; bool attribute (cpu `integrated_graphics`) → `{"type": "boolean"}`.
- [TS-3] Consistency with the validator: for every category, a filter built from the first value of each enum/num attribute in `$eq` form (schema-conformant) passes `validate_filters`; a key not in `properties` is rejected by the validator too. (No `jsonschema` package is installed — check structure directly; do not add it.)
- [TS-4] Unknown category → `ValueError`; `json.dumps` of all schemas works.

## Amendment 1 (2026-10-09, user decision after test_1)

- [TL-invalid-shape] For each tool, an `invalid` call (unknown category, bad filter, `bad_json`, `bad_arg`) returns the same keys in the same order as its valid result, with `count: null` (search / options / products), `truncated: null` and `ids: []` (products), `product_count: null`, `label: null`, `filters: []` (filters_by_category), `applied: {}`, `options: []`, non-empty `errors`; `category` = the given string or `null` for a non-string. A valid empty query still returns `count: 0`. Contract → `tools_api.md` § Invalid result shape.

## Commands

```
source scripts/dev/env.sh
uv run --locked pytest tests/integration tests/unit -q
scripts/dev/check.sh
```

## Done

- All cases implemented with `[ID]` in the test name or docstring; S0 tests updated as above; `scripts/dev/check.sh` green or failures reported.
- If a scenario is empty on the real data (oracle), replace it with a non-empty one and record it; never change expected values to match the code.
- `agent_docs/reports/test_1.md`: per ID pass/fail, expected vs actual, @Coder action, commands + exit codes.
- Append `TEST_PASS` / `TEST_FAIL` (one-line reason) to `agent_docs/progress/stage_1.md`; Russian verdict to the user.
