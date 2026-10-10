# Test report — Stage 1 (query tools without LLM)

Date: 2026-10-09 · Instruction: `agent_docs/instructions/tester_1.md` · Contracts: `tools_api` (REFINED S1), `taxonomy` § S1 additions · Verdict: **PASS after re-test** (first run FAIL, see below)

## Re-test after amendment 1 — invalid result shape (2026-10-09)

The contract (`tools_api` § Invalid result shape) and `tester_1.md` (amended TL-status, new TL-invalid-shape) now require the following when the status is `invalid`:
- the result keeps every key of the tool's normal result, in the same order;
- `count`, `truncated`, `product_count` and `label` are `null`;
- `applied`, `ids`, `options` and `filters` are empty;
- `category` is the caller's value if it is a string, otherwise `null`;
- `errors` is non-empty.

@Coder changed `executor.py` and `schemas.py` to match.

| ID | Result | Notes |
|---|---|---|
| TL-status (updated) | pass | 3 tools × 4 invalid cases. The assertion was `result.get("count", 0) == 0`; it is now strict: the key is present and `count is None`, `applied == {}`, and for `get_products` `ids == []` and `truncated is None` |
| TL-invalid-shape (new) | pass | 24 cases across all four tools: unknown category, unknown value, bad op, `bad_json`, `bad_arg` (wrong `filters` type, non-string `category`, extra argument, `limit: 0`), and an unknown key in `keys`. Each result has the same key list and order as that tool's valid result. The null keys are `None` and the empty collections have the right type (`{}` or `[]`). `category` is the given string (`"psu"`, `"gpu"`) or `null` (for `5`, `["gpu"]`, and broken JSON). `errors` contains the expected reason, and the result is strict JSON |
| TL-invalid-shape: valid empty query (new) | pass | GT 210 + vram ≥ 16 through `search_with_filters`, `get_options` and `get_products`. Each returns `empty` or `not_found` with `count: 0` (an int, not null) in the normal key order; `get_products` also returns `truncated: false` and `ids: []` |

The unknown-tool result `{status, errors}` is unchanged. The amendment covers each tool's own result shape, and an unknown tool has none.

Commands: `scripts/dev/check.sh` exit 0. Ruff: all checks passed. Mypy: no issues in 23 files. Bandit: no findings. Tests: 409 passed, 0 failed (382 + 27 new).

The earlier Planner note about `count: 0` in invalid results is resolved by amendment 1.

## Re-test after FIX (2026-10-09)

Coder's fix (progress `FIX / READY_FOR_TEST`): `taxonomy._normalize_scalar` turns `OverflowError` and non-finite numbers into `bad_type` for every `num` attribute; `tools.run_tool` turns any `ValueError` from `json.loads` into `bad_json`; `ProductsArgs.limit` gets `le = 2**63 - 1`. Side effect: every `price` `bad_type` now has allowed `["number >= 0"]`. That is consistent with the contract, and the S1 tests did not depend on the old value.

| Defect | Status | How it was checked |
|---|---|---|
| D-1 huge int | fixed | `price $lte 10**400` → `invalid` `price/bad_type` (allowed `["number >= 0"]`); `vram $gte 10**400` → `vram/bad_type` |
| D-2 > 4300-digit JSON int | fixed | → `invalid` `args/bad_json`; invalid UTF-8 bytes still → `bad_json` |
| D-3 huge `limit` | fixed | `10**30` and `2**63` → `limit/bad_arg`; `2**63 - 1` works (all ids, `truncated false`) |
| D-4 NaN price | fixed | `NaN` → `price/bad_type`; result is strict JSON (`allow_nan=False`) |

All 9 tests that failed before now pass, and they pass for the right reason. I tightened `test_bad_numbers_never_raise`: it used to check only that nothing was raised, and now it asserts the exact `(field, reason)`.

New tests (in scope: TL-bad-input / VS-4), all pass:
- `test_tools.py::test_non_finite_numbers_invalid`: 6 inputs × 3 tools. `NaN` / `Infinity` / `-Infinity` / `1e400` on `vram`, on a `$in` item, on ram `frequency $eq`, and on `price` → `bad_type`, with a strict JSON result. Before the fix, the non-price `NaN` case was accepted silently.
- `test_tools.py::test_limit_bounds`: the `limit` bounds and the invalid-bytes case.
- `test_validator_s1.py::test_non_finite_bad_type`: 7 unit cases. Non-finite numbers and huge ints on `num` / `num` with only `$eq` / `price` → `bad_type`, `suggest []`, and price allowed `["number >= 0"]`.

Commands: `scripts/dev/check.sh` exit 0. Ruff: all checks passed. Mypy: no issues in 23 files. Bandit: no findings. Tests: 382 passed, 0 failed (356 + 26 new).

Remaining notes, none blocking:
- `tool_schemas` `limit` has `minimum: 1` and no `maximum`. A schema-valid `limit > 2**63 - 1` gets `bad_arg`, which is harmless.
- @Planner: invalid results keep `count: 0` (see the note below); confirm the contract wording.

---

## First run

All cases in `tester_1.md` pass. The verdict is FAIL because of three defects that break the contract rule "`run_tool` / the validator never raise on bad input" plus one that lets a non-number through the price filter. They all come from extreme numeric input. Valid real-data queries are not affected, but an LLM can send any of these values, and S2/S4 rely on `run_tool` never raising.

## Files

- `tests/integration/conftest.py` — new session fixture `ctx` = `ToolContext(sessionmaker(engine), refresh_filters(session))`.
- `tests/integration/catalog_testlib.py` — new `oracle_values(slug)` (CSV rows as filter values + `price`, `availability`, `source_id`) and `db_ids(engine)` (`source_id` → `products.id` with one `select(Product.id, Product.source_id)`, asserts uniqueness).
- `tests/integration/test_filters.py` — FLT-1…FLT-4, TAX-7 (18 tests).
- `tests/integration/test_tools.py` — TL-* (49 tests).
- `tests/unit/test_validator_s1.py` — VS-1…VS-4 (33 tests; small hand-built taxonomy with real gpu model names and real `key_alt`).
- `tests/unit/test_tool_schemas.py` — TS-1…TS-4 (9 tests; taxonomy from `refresh_filters` on a tmp DB built from the real CSV; schema conformance checked by a small structural checker, since `jsonschema` is not installed).
- S0 tests updated: `tests/integration/test_taxonomy.py`, `tests/unit/test_taxonomy_validator.py`.

## S0 test changes (shape only, nothing weakened)

| Test | Before | After |
|---|---|---|
| TAX-2 | `attributes` keys == YAML agent keys | == YAML agent keys + `["price"]` (last) |
| TAX-3 | count/sort/range check on every attribute | same, `price` skipped (no `values`; range checked in FLT-2) |
| TAX-4 | value sets == CSV cells for every attribute | same, `price` skipped (not an attribute column) |
| TAX-5, TAX-6 | — | unchanged, pass (`_row_filters` comes from YAML; `price` has empty `values`) |
| VAL-* fixture | `TaxAttribute` without `ops` | `ops` added (`["$eq","$in"]` for enum/bool, 4 ops for num) |
| VAL-3 | hard-coded allowed lists | allowed == the attribute's `ops` (same values); extra case in `test_validator_s1.py::test_ops_come_from_taxonomy`: a num attribute with `ops: ["$eq"]` rejects `$gte` with allowed `["$eq"]` |

## Results per ID

| ID | Result | Notes |
|---|---|---|
| TAX-1…TAX-6 | pass | after the shape update above |
| VAL-1…VAL-7 | pass | |
| FLT-1 | pass | `get_all_filters` == `json.loads(taxonomy.json)` written by `write_taxonomy(build_taxonomy(...))`, byte-identical text (key order); `refresh_filters` → `Taxonomy`, `model_dump(exclude_unset)` == dict |
| FLT-2 | pass | ×5: `price` last, key order, `ops`, `values == []`, `unit RUB`, range == CSV min/max price, integral bounds are JSON ints |
| FLT-3 | pass | ×5: `num` → 4 ops, others → `$eq`,`$in`; type == YAML type |
| FLT-4 | pass | 5 entries in slug order; `product_count` == CSV rows (62/105/202/283/347) |
| TAX-7 | pass | static AST check: `src/catalog/{filters,query,taxonomy,executor,tools,schemas}.py` import no `dev`/`yaml`/`tests`/`scripts` |
| VS-1 | pass (except NaN, see D-4) | `$lte 13000`, `$gte 5000 + $lte 20000` → floats; `$eq`/`$in` → `bad_op` allowed `["$gte","$lte"]`; `-1` → `bad_type` `["number >= 0"]`; text/bool → `bad_type` |
| VS-2 | pass | `"5070"` → suggest contains `RTX 5070`, ≤ 3, ⊂ allowed; num suggest keeps typed values; `$in ["rtx 5070","RTX 5070 TI"]` → both canonical |
| VS-3 | pass | `"память"` → `vram` in suggest; `"zzz"` → `[]`; `"бюджет"` → `price` first |
| VS-4 | pass (except huge int, see D-1) | other reasons → `suggest == []`; VAL-7 inputs + price garbage → errors, no raise |
| TL-filters | pass | gpu → `filters` == gpu attributes of `get_all_filters` incl. `price`; `psu` → `invalid`, allowed = 5 slugs |
| TL-ops | pass | 13 scenarios, `count` == oracle and `ids` set == oracle: cpu AM5 + cores ≥ 8 (13); gpu `$in` RTX 5070/5070 Ti (16); gpu AMD + vram ≥ 16 (1); motherboard AM4+DDR4+price ≤ 13000 (17); ram DDR4 3200 16 (44); storage SSD M.2 1000 (51); gpu GT 1030 (5); storage price 5000–10000 (76); `{}` per category = row count |
| TL-status | pass | `found` above; GT 210 + vram ≥ 16 → `empty` / `not_found`, `ids []`; `get_options` → `empty`; invalid (unknown key `память`, unknown value `5070`, bad op on enum, `$eq` on price) × 3 tools → one error with `allowed` + `suggest` (`vram`, `RTX 5070` + `RTX 5070 Ti`) |
| TL-applied | pass | `"rtx 5070"` → `"RTX 5070"`, `vram`/`price` bounds → float, in all 3 tools |
| TL-options | pass | RTX 5070 default keys = `[brand]` (gpu_vendor/vram/memory_type single-valued → omitted; `gpu_model`, `price` excluded); brand counts == oracle; `keys:[price]` → range 103990–131499, `values []`; facet `keys:[gpu_model]` with `gpu_model`+`brand: Palit` → counts over Palit == oracle; ram DDR4 `frequency`/`capacity` → all values ascending + range == oracle; cpu `model` (> 20 values) → top 20 by count desc, value; unknown key in `keys` → `invalid` with suggest `vram` |
| TL-order | pass | motherboard AM5 (21 in stock / 43 on order / 1 out of stock) and gpu RTX 5070/5070 Ti (price ties → id tie-break) == oracle order (rank, price, id); `limit 3` → first 3, `truncated true`, `count` unchanged; `limit == count` → `truncated false` |
| TL-ids | pass | all ids ⊂ non-deleted `products.id`, plain `int`, `json.dumps` works |
| TL-determinism | pass | 5 calls (all 4 tools + an invalid one) twice → identical JSON |
| TL-bad-input | **fail (D-1…D-4)** | listed cases pass: unknown tool / `None` → `unknown_tool` (allowed = 4 tool names); `"{not json"`, `"[1, 2]"`, `""`, `"null"` → `bad_json`; `limit 0` / `"5"` / `true`, `filters: []`, extra arg, missing `category`, `keys: "brand"`, `category: 5`, args as a list → `bad_arg`; JSON-string args == dict args. Extra contract cases (numbers) fail — see defects |
| TS-1 | pass | one `filters_by_category`, enum = 5 slugs, OpenAI shape, `additionalProperties false` |
| TS-2 | pass | 3 tools; `filters.properties` = gpu YAML agent keys + `price`; `additionalProperties false` at filters and op level; op keys == `ops`; `gpu_model.$eq` enum == taxonomy values; `$in` = array of the same, `minItems 1`; `price` only `$gte`/`$lte` with `minimum 0`; cpu `integrated_graphics` → `{"type":"boolean"}`; `keys` enum, `limit` integer ≥ 1 |
| TS-3 | pass | ×5: for every attribute and every op in `ops`, a schema-conformant single filter (first value / price bounds) passes the validator; ops outside `ops` rejected by both; combined `$eq` filter of all attributes passes both; foreign key and card attributes rejected by both; `{}` accepted by both |
| TS-4 | pass | `tool_schemas(tax, "tv")` → `ValueError`; all schemas `json.dumps` |

Scenario replacements: none — every TL-ops scenario is non-empty on the real data (oracle sizes above), the empty scenario is empty.

## Defects (@Coder)

All found by extra TL-bad-input / VS-4 cases built from the contract rules: "`run_tool` never raises for bad input (… wrong arg types, validator errors → `status: invalid`)", "validator: pure, never raises", "`price` accepts `$gte` / `$lte` with any number ≥ 0".

**D-1 (major) — validator raises `OverflowError` on an integer too large for float.** `src/catalog/taxonomy.py:130` (`return float(value)` in `_normalize_scalar`). Valid JSON such as `1e400` written as a long integer reaches it.
Repro: `validate_filters(tax, "gpu", {"price": {"$gte": 10**400}})` (also `vram $gte` / `$eq`) → `OverflowError: int too large to convert to float`; via `run_tool("search_with_filters", {"category": "gpu", "filters": {"price": {"$lte": 10**400}}}, ctx)` it propagates out of `run_tool`.
Expected: an error item (e.g. `bad_type`), no exception. Tests: `test_validator_s1.py::test_never_raises_on_huge_int[*]` (3), `test_tools.py::test_bad_numbers_never_raise[price-huge-int|num-huge-int]`.

**D-2 (minor) — `run_tool` raises `ValueError` on a JSON string with a > 4300-digit integer.** `src/catalog/tools.py:99` catches only `json.JSONDecodeError, UnicodeDecodeError`; Python's `json.loads` raises plain `ValueError` ("Exceeds the limit (4300 digits) for integer string conversion"). Expected `bad_json`. Repro: `run_tool("search_with_filters", '{"category": "gpu", "filters": {"price": {"$lte": 1' + "0"*5000 + '}}}', ctx)`. Test: `test_bad_numbers_never_raise[json-5000-digit-int]`.

**D-3 (minor) — huge `limit` raises from SQLite.** `src/catalog/schemas.py:48` (`limit` has `ge=1` but no upper bound) → `src/catalog/query.py:243` `stmt.limit(limit)` → `OverflowError: Python int too large to convert to SQLite INTEGER` out of `run_tool`. This is model input, not a DB fault. Repro: `run_tool("get_products", {"category": "gpu", "limit": 10**30}, ctx)`. Expected `bad_arg` (or clamp). Test: `test_bad_numbers_never_raise[limit-huge]`.

**D-4 (minor) — `NaN` passes the price filter.** `src/catalog/taxonomy.py:249` checks `float(canon) < 0`, which is false for NaN; `json.loads` accepts `NaN`. Result: `{"status": "empty", "applied": {"price": {"$lte": NaN}}}` — not "a number ≥ 0", and the result is not strict JSON (`json.dumps(..., allow_nan=False)` fails), which matters for tool messages sent back to the LLM. Repro: `run_tool("search_with_filters", '{"category": "gpu", "filters": {"price": {"$lte": NaN}}}', ctx)`. Expected `bad_type` with allowed `["number >= 0"]`. Tests: `test_validator_s1.py::test_price_nan_rejected`, `test_tools.py::test_price_nan_invalid`. Related, not tested: `NaN` / `Infinity` on `num` attribute bounds (`vram $gte NaN`) are also accepted and echoed in `applied`; `Infinity` on price is accepted (≥ 0, arguably fine) but also breaks strict JSON. Suggested fix: reject non-finite numbers in `_normalize_scalar` as `bad_type`.

## Notes on Coder-chosen behaviours (consistent with the contract)

- `get_options` returns explicitly listed keys even when the subset is empty (status `empty`): the contract omits keys with < 2 values "unless listed in `keys`", so this is consistent.
- Unknown tool → `{status, errors}` only: the contract fixes no shape for this case (no tool, so no tool shape); consistent.
- `bad_json` / `bad_arg` → the tool's normal `invalid` shape: consistent ("→ `status: invalid`").
- Instruction wording "invalid … no `count`" vs code: invalid results of `search_with_filters` / `get_options` / `get_products` contain `count: 0`, `applied: {}` (and `ids: []`). The contract says "`invalid` (errors, no query)" and lists `count` in the result keys, so I read it as "no query was run" and asserted `count == 0`, not that the key is absent. @Planner: confirm, or ask @Coder to drop `count` from invalid results.

## Commands and exit codes

```
source scripts/dev/env.sh
uv run --locked pytest tests/integration tests/unit -q      # exit 1: 9 failed, 240 passed
scripts/dev/check.sh                                         # exit 1
  == lint       ruff: All checks passed
  == typecheck  mypy: Success, no issues found in 23 source files
  == bandit     no findings
  == tests      9 failed, 347 passed (all failures = D-1…D-4)
```

Before the S0 shape update, `check.sh` failed at collection (`test_taxonomy_validator.py`) and on 15 TAX-2/3/4 cases; after the update those all pass.

## Next step

@Coder: fix D-1…D-4 in `src/catalog/taxonomy.py`, `src/catalog/tools.py`, `src/catalog/schemas.py`. Then @Tester re-runs `scripts/dev/check.sh`. No test changes are expected.
