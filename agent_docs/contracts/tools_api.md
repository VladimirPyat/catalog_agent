# Contract: tools_api

Status: STABLE (S1 `TEST_PASS` 2026-10-09, 409 tests, `agent_docs/reports/test_1.md`); CR-001 amendment 2026-10-11 (ToolContext `availability_order`).
Changelog:
- Architect v3 draft.
- S1 pass 1 (2026-10-08): `search_products` with nearest match, cards, text match.
- S1 pass 2 (2026-10-09): user workflow — `get_all_filters`, `filters_by_category`, `search_with_filters`, `get_options`, `get_products` (ids); price as a filter.
- S1 pass 3 (2026-10-09): user answers — no relaxation; no config in S1 (deliver-or-clarify threshold → S2); statuses `found | empty | invalid`; internal DB ids; `$in` with several values allowed.
- S1 amendment 1 (2026-10-09, user decision after test_1): uniform `invalid` shape — every key present; unknown scalars (`count`, `truncated`, `product_count`, `label`) = `null`, collections empty (§ Invalid result shape).
- STABLE (2026-10-09): implemented and tested in S1. Clarified from fixes D-1…D-4: non-finite or float-overflowing numbers → `bad_type` (results are strict JSON, no NaN/Infinity); price `bad_type` allowed = `["number >= 0"]`; `limit` ≤ 2**63 − 1 (SQLite INTEGER) else `bad_arg`; unknown tool → `{status, errors}` only (no tool shape).
- S4 T1 (2026-10-11, `TEST_PASS`, report `test_4_t1.md`): § Non-tool lookups — `skus_by_ids` / `products_by_ids` in `src/catalog/lookup.py`; not in `tool_schemas` / `run_tool`; agent snapshot unchanged (D-028).
- CR-001 / fix_005 (2026-10-11): optional `ToolContext.availability_order` passed through to `get_products` (agent config); default order unchanged when unset.

- Purpose: what the agent (S2) can ask the catalog; eval (S4) replays gold tool calls through the same dispatcher. The LLM never writes SQL (D-009); product ids in replies come only from `get_products`; links and cards are built by the backend (S3). Non-tool lookups enrich ids for eval / UI without exposing them to the LLM.
- Producer: `src/catalog/filters.py` (`get_all_filters`, `category_list`), `src/catalog/executor.py`, `src/catalog/tools.py` (`tool_schemas`, `run_tool`), `src/catalog/lookup.py` (`skus_by_ids`, `products_by_ids`). Consumers: agent (S2, tools only), api/web (S3), eval (S4), `dev.catalog_build taxonomy` (snapshot file).

## Agent workflow these tools serve (S2 implements it)

1. Category from the list in the system prompt — no tool call.
2. `filters_by_category(category)` (S2 may inject the result by code).
3. Code builds `search_with_filters`, `get_options`, `get_products` schemas for that category.
4. `search_with_filters` with filters found in the request (several values per key allowed via `$in`).
5. Zero or too many (threshold from S2 config) → reply shows the applied filters and asks to refine; `get_options` gives value counts for buttons.
6. `get_products` → ids or `not_found`.

## `get_all_filters(session) -> dict` (code, not a tool)

Computed from the DB (`is_deleted = false`) at app start and after a catalog import; same shape as `taxonomy.json` (contract `taxonomy` § S1 additions: `price` pseudo-filter, `ops`):

```json
{"categories": [{"slug": "gpu", "label": "Видеокарты", "slug_alt": ["видюха", "GPU"], "product_count": 105,
  "attributes": [
    {"key": "gpu_model", "label": "Видеочип", "key_alt": ["чип"], "type": "enum", "unit": null,
     "applies_when": null, "ops": ["$eq", "$in"], "values": [{"value": "RTX 5060", "count": 15}]},
    {"key": "price", "label": "Цена", "key_alt": ["цена", "стоимость", "бюджет"], "type": "num", "unit": "RUB",
     "applies_when": null, "ops": ["$gte", "$lte"], "range": {"min": 2990, "max": 884799}, "values": []}],
  "card_attributes": [{"key": "bus_width", "label": "Шина памяти", "unit": "bit"}]}]}
```

`category_list(filters_json)` → `[{slug, label, slug_alt, product_count}]` for the system prompt.

## Common filter args

| Arg | Type | Notes |
|---|---|---|
| `category` | str | taxonomy slug |
| `filters` | object `{key: {op: value}}` | keys = the category's filters incl. `price`; ops per filter `ops`; `$in` = list of 1+ values; checked by `validate_filters`; `{}` allowed (whole category) |

Size tolerance (S4): for `storage.capacity`, `$eq` / `$in` treat decimal and binary sizes as one value — pairs 250↔256, 500↔512, 1000↔1024, 2000↔2048, 4000↔4096 (`src/catalog/equivalents.py`); the validator accepts either form and the query matches both; `applied` keeps the value as sent.

## Tool `filters_by_category`

Args `{category}`. Result `{status: ok | invalid, category, label, product_count, filters: [...attributes of the category as in get_all_filters...], errors}`.

## Tool `search_with_filters`

Args: common. Result:

```json
{"status": "found", "category": "gpu", "applied": {"gpu_model": {"$in": ["RTX 5070", "RTX 5070 Ti"]}}, "count": 16, "errors": []}
```

- `status`: `invalid` (errors, no query, `count: null` — § Invalid result shape) | `empty` (`count = 0`) | `found` (`count ≥ 1`). Deliver-or-clarify is decided by the agent against its S2 config threshold.
- `applied` = normalised filters (canonical enum spelling, numbers as float) — what the agent shows to the user when asking to refine.

## Tool `get_options`

Args: common + `keys` (optional list of filter keys; default = filters of the category not in `filters`, except `price`). Result:
`{status: ok | empty | invalid, category, applied, count, options: [{key, label, type, unit, values [{value, count}], range {min, max} | null}], errors}` — counts inside the current subset; keys with < 2 distinct values in the subset omitted unless listed in `keys`; enum/str/bool values by count desc then value, ≤ 20 per key; `num` all distinct values ascending + range; `price` → range only, `values: []`. Facet rule: a key listed in `keys` that is also in `filters` is counted over the subset with its own filter removed (shows the alternatives under the other filters).

## Tool `get_products`

Args: common + `limit` (optional int ≥ 1; absent → all ids). Result:

```json
{"status": "found", "category": "gpu", "applied": {"gpu_model": {"$eq": "RTX 5070"}}, "count": 11, "ids": [412, 398], "truncated": false, "errors": []}
```

- `status`: `found` | `not_found` (`ids: []`) | `invalid`.
- `ids` = `products.id` (internal DB id, stable across re-imports); order: availability ranks from `availability_order`, then price asc, then id. Default order when unset: `in_stock` → `on_order` → `out_of_stock` (`catalog.query.DEFAULT_AVAILABILITY_ORDER`). Agent runtime supplies `config/agent.yaml` `availability_order` via `ToolContext` (see below). `truncated` = `count > len(ids)`.

## Dispatcher and schemas

- `run_tool(name, args, ctx) -> dict`: `args` dict or JSON string; `ctx` = session factory + current taxonomy/`get_all_filters` output + optional ordering; JSON-serialisable result; never raises for bad input (unknown tool, bad JSON, wrong arg types, validator errors → `status: invalid`); DB faults raise.
- `ToolContext` fields (logical): `session_factory`, `taxonomy`, and optional `availability_order: Sequence[str] | None`. When `availability_order` is set (non-empty), `run_tool` → `get_products` passes it to the executor; when `None` / omitted, executor default applies. Other tools ignore the field.
- `tool_schemas(filters_json, category=None) -> list[dict]` (OpenAI function-calling format `{"type": "function", "function": {"name", "description", "parameters"}}`): without category → `filters_by_category` (`category` enum = slugs); with category → `search_with_filters`, `get_options`, `get_products`, where `filters.properties` = that category's keys, each an object of its `ops` (`$eq`: enum of values, or number for `num`; `$in`: array of the same, `minItems: 1`; `$gte` / `$lte`: number); `additionalProperties: false`; descriptions in English, short.

## Invalid result shape (amendment 1)

On `status: invalid` no query runs, and the result keeps every key of the tool's normal shape (same key order):
- `count` = `null` (`search_with_filters`, `get_options`, `get_products`); `truncated` = `null` (`get_products`); `product_count` = `null`, `label` = `null` (`filters_by_category`);
- `applied` = `{}`; `ids` = `[]`; `options` = `[]`; `filters` = `[]`;
- `category` = the given value if it is a string, else `null`; `errors` non-empty.
`count: 0` means a valid query with no products (`empty` / `not_found`) and never appears with `invalid`.

## Errors (observation for the model)

`errors` = `[{field, reason, allowed, suggest}]`: validator reasons (`unknown_category`, `unknown_key`, `bad_op`, `bad_type`, `unknown_value`) + `unknown_tool`, `bad_json`, `bad_arg`. `suggest` = up to 3 closest allowed items (rapidfuzz, contract `taxonomy`), `[]` if none.

## Non-tool lookups (S4 T1)

Code-only helpers in `src/catalog/lookup.py`. **Not** in `tool_schemas`, **not** callable via `run_tool`, never shown to the LLM. Agent / prompts / `config/agent.yaml` unchanged → D-028 snapshot holds. SKU = `products.source_id` (shop code, unique, TEXT with leading zeros).

| Function | Input | Output |
|---|---|---|
| `skus_by_ids(session, ids)` | sequence of internal `products.id` | `list[str]` of `source_id`, **same order** as input (duplicates preserved) |
| `products_by_ids(session, ids)` | same | `list[dict]` full rows, same order |

Rules (both):
- Empty `ids` → `[]` without a DB query.
- Unknown id or soft-deleted (`is_deleted = true`) → `LookupError` listing missing ids (first-occurrence order).
- Single query path with `WHERE id IN …`, chunked by 500; attribute values via `selectinload` (no N+1). Read-only.

`products_by_ids` item (JSON-serialisable, key order fixed):

```json
{"id": 412, "source_id": "117290", "category": "gpu", "name": "Видеокарта …", "model_code": "…",
 "price": "54999.00", "availability": "in_stock",
 "attributes": {"brand": "MSI", "gpu_model": "RTX 5060 Ti", "vram": 16.0}}
```

- `price` = string with 2 decimals (from `Numeric`, no float rounding).
- `attributes` = all stored values of the product (incl. card-only / `agent_filterable = false`); key → `value_num` for `num`, bool for `bool`, else `value_str`; missing values omitted; keys ordered by `attribute_id`.

Consumers: eval runner/scorer (`matched_skus`, `delivered_skus`, human table); S3 cards (`s3_catalog_cards` projects these rows). Optional HTTP lookup → S3 / Part B of the ticket.

Success check: `agent_docs/reports/test_4_t1.md` (LOOKUP-1…5 + chunk boundary); ids from `get_products` → SKUs match CSV `source_id`.

## Success check (S1)

- `get_all_filters` = `taxonomy.json` categories; every count = DB count; price range = DB min/max.
- Every op incl. `price` bounds and multi-value `$in`: `count` and `ids` equal an independent CSV oracle on the real data.
- Each status reachable; `get_options` counts = oracle; `ids` order as above; ids ⊂ DB; same call twice → identical JSON; generated schemas valid and accept/reject the right args.

## Open points

- S3 (2026-10-11, ticket `agent_docs/drafts/tickets/s3_catalog_cards.md`): `cards_by_ids` in `src/catalog/cards.py` + `config/cards.yaml` projects `products_by_ids` rows for the UI; still non-tool, no LLM exposure.
- S2 (plan 2026-10-10): thresholds in `config/agent.yaml`; inject category filter schemas by code (model need not call `filters_by_category`); `limit` maximum in tool schemas may equal `max_ids`; category reset = re-classify on 0 filters / new query (no catalog `new_search` tool in MVP); agent-level `finish` is not an executor tool. S2 BUG-001 (2026-10-10): `too_many` / `within_limit` and `get_products_forbidden` seen by the LLM are **agent-layer annotations** (`src/agent/orchestrator.py`, contract `agent_reply` § Search observation), not executor fields — `run_tool` results keep the shapes above. S5: name/token search, tags, compound filters, compatibility.
