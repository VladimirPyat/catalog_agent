# Coder instructions — Stage 1 (query tools without LLM)

Status: INSTRUCTIONS_READY (2026-10-09). Plan → `agent_docs/plans/stage_1.md` (pass 3, user ✅). Contracts → `agent_docs/contracts/tools_api.md` (REFINED in S1), `agent_docs/contracts/taxonomy.md` § S1 additions. Run mode: default sandbox (offline, no network, no containers).

## Context

S0 built: `src/catalog/taxonomy.py` (pydantic models, `load_taxonomy`, `validate_filters`), `src/catalog/query.py` (`build_query`, `find_products`, `count_products`), `src/db/{orm,session}.py`, `dev/catalog_build/taxonomy_build.py` (`build_taxonomy(session, categories_dir)`, `write_taxonomy`, CLI `taxonomy`). Real DB: 999 products. Read these files and both contracts before coding.

**Key point — taxonomy refresh at runtime.** Today the DB → filters computation exists only in `dev/catalog_build/taxonomy_build.py`; `src/` has only `load_taxonomy(path)` and must never import `dev/`. Move the computation into runtime `src/catalog/filters.py` (`get_all_filters(session)` + `refresh_filters(session)`), the entry point the app calls at startup and after a catalog import. `dev/catalog_build/taxonomy_build.py` becomes a thin wrapper: it checks DB vs category configs, calls `get_all_filters`, and writes `taxonomy.json` as a snapshot. No duplicated logic.

Write scope: `src/catalog/`, `dev/catalog_build/taxonomy_build.py` (+ `__main__.py` only if the call changes), `manuals/architecture.md`, `data/taxonomy/` (rebuild via the CLI). Do not touch `tests/`, `config/`, `data/catalog_ready/`, `alembic/`, dependencies, `uv.lock`. No new files outside `src/catalog/`. No config file in S1 (thresholds → S2).

Conventions: docstrings Russian, identifiers/comments English; full type hints (mypy clean); pydantic models with `extra="forbid"`; deterministic output (stable sort keys); `src/` never imports `dev`, `tests`, `scripts`. `rapidfuzz` is installed (no other new deps; there is no `jsonschema` package — do not add it).

## Steps

### 1. `src/catalog/filters.py` (new) — filters from the DB

- `class CatalogDataError(Exception)` — inconsistent DB data (e.g. several `source` values, attribute named `price`).
- `get_all_filters(session) -> dict[str, Any]`: full taxonomy dict exactly as `taxonomy.json` today (`version` 1, `source`, `price_list_date`, `categories`), computed from the DB only (`is_deleted = false`), no YAML:
  - categories ordered by `slug`; attributes ordered by `attributes.id`; `agent_filterable` from the DB splits `attributes` / `card_attributes`;
  - per attribute keys in this order: `key, label, key_alt, type, unit, applies_when, ops, [range], values` — `ops` = `["$eq", "$in", "$gte", "$lte"]` for `num`, `["$eq", "$in"]` otherwise; value counts and sorting exactly as the current `_value_counts` (move that code, do not copy it);
  - append the `price` pseudo-filter last in `attributes`: `{"key": "price", "label": "Цена", "key_alt": ["цена", "стоимость", "бюджет"], "type": "num", "unit": "RUB", "applies_when": null, "ops": ["$gte", "$lte"], "range": {"min": <min price>, "max": <max price>}, "values": []}` over non-deleted products of the category; prices as JSON numbers (int when integral, else float with 2 decimals); module constants for the label/aliases;
  - an agent attribute named `price` → `CatalogDataError`.
- `refresh_filters(session) -> Taxonomy` = `Taxonomy.model_validate(get_all_filters(session))`. Docstring: call at app start and after a catalog import.
- `category_list(tax: Taxonomy) -> list[dict]` → `[{slug, label, slug_alt, product_count}]` (system prompt in S2).

### 2. `dev/catalog_build/taxonomy_build.py` — snapshot only

- `build_taxonomy(session, categories_dir=CATEGORIES_DIR)`: keep the existing DB-vs-config checks (category in DB, attribute keys = config keys), then return `get_all_filters(session)`; wrap `CatalogDataError` into `CatalogBuildError`. Remove the moved helpers. `write_taxonomy` unchanged.
- First build into `--out-dir data/tmp/tax_s1` and compare with `data/taxonomy/taxonomy.json` in a throwaway snippet: after removing `ops` and the `price` entries the two dicts must be equal. Then rebuild for real: `uv run --locked python -m dev.catalog_build taxonomy`.

### 3. `src/catalog/taxonomy.py` — model + validator

- `TaxAttribute.ops: list[Literal["$eq", "$in", "$gte", "$lte"]]` (required).
- Valid ops per attribute = `attr.ops` (replace the type-based `NUM_OPS` / `SCALAR_OPS` choice). For an attribute with empty `values` and `type == "num"` (price): `$gte` / `$lte` accept any number ≥ 0; negative → `bad_type`, `allowed = ["number >= 0"]`.
- `FilterError.suggest: list[Any] = []`. Fill it for:
  - `unknown_value`: up to 3 items of `allowed`, `rapidfuzz.process.extract(str(query), [str(v) …], scorer=fuzz.WRatio, score_cutoff=60, limit=…)`, ties → higher product count, then value; return the original typed values;
  - `unknown_key`: match the query against every agent key and its `key_alt` (map alias → key), dedupe, up to 3 keys;
  - other reasons: `[]`.
- Still pure and never raises.

### 4. `src/catalog/query.py` — price, options, ordered ids

- `build_query` / `_check_filters`: the key `price` maps to `Product.price` (`$gte` / `$lte`, compare with `Decimal(str(value))`), not to EAV; other keys unchanged.
- `value_counts(session, category, filters, attr: TaxAttribute) -> list[tuple[value, count]]` — counts of the attribute's values among products matching `filters` (same typing/sorting rules as `get_all_filters`); `price_range(session, category, filters) -> tuple[min, max] | None`.
- `find_product_ids(session, category, filters, *, availability_order=("in_stock", "on_order", "out_of_stock"), limit=None) -> tuple[int, list[int]]` — total count + ids ordered by availability rank (SQL `CASE`), then `price` asc, then `Product.id` asc. `availability_order` is a parameter (S2 config passes it).
- Keep `find_products` / `count_products` behaviour (S0 tests).

### 5. `src/catalog/schemas.py` (new) — tool args/results

Pydantic models per `tools_api`: `FiltersByCategoryArgs {category}`, `SearchArgs {category, filters = {}}`, `OptionsArgs(SearchArgs) {keys: list[str] | None}`, `ProductsArgs(SearchArgs) {limit: int | None (≥ 1)}`; result models or typed dicts with exactly the contract keys; `ToolError {field, reason, allowed, suggest}` with reasons incl. `unknown_tool`, `bad_json`, `bad_arg`.

### 6. `src/catalog/executor.py` (new) — the four tools

Each takes `(session, tax: Taxonomy, args)` and returns a JSON-safe dict (contract shapes, key order as in the contract examples):
- `filters_by_category` → category attributes as in `get_all_filters`.
- `search_with_filters` → validate (`validate_filters`; errors → `invalid`, no query) → `count` → `found` / `empty`; `applied` = normalised filters.
- `get_options` → default keys = category keys not in `filters`, except `price`; facet rule for listed keys that are filtered (count without their own filter); omit keys with < 2 distinct values unless listed; enum/str/bool ≤ 20 values by count desc then value; `num` all values ascending + range; `price` → `range` only; unknown key in `keys` → `invalid` (`unknown_key`, suggest).
- `get_products` → `find_product_ids` → `found` / `not_found`, `truncated = count > len(ids)`.

### 7. `src/catalog/tools.py` (new) — schemas + dispatcher

- `@dataclass ToolContext(session_factory, taxonomy: Taxonomy)`.
- `run_tool(name, args, ctx) -> dict`: `args` dict or JSON string (`bad_json` on parse failure, `bad_arg` on pydantic `ValidationError` — one `ToolError` per pydantic error, `field` = dotted loc), `unknown_tool` (allowed = tool names); opens a session from `ctx.session_factory`; never raises for bad input; DB errors propagate.
- `tool_schemas(tax, category=None) -> list[dict]` — OpenAI format `{"type": "function", "function": {"name", "description", "parameters"}}`:
  - no category → `[filters_by_category]` with `category: {"type": "string", "enum": [slugs]}`;
  - with category → `search_with_filters`, `get_options`, `get_products`; `filters` = `{"type": "object", "properties": {key: op-object}, "additionalProperties": false}`; op-object properties only from `attr.ops`: `$eq` → `{"type": "string", "enum": values}` (enum/str), `{"type": "boolean"}` (bool), `{"type": "number", "enum": values}` (num with values); `$in` → `{"type": "array", "items": <same as $eq>, "minItems": 1}`; `$gte` / `$lte` → `{"type": "number"}` (`"minimum": 0` for price); `additionalProperties: false`, `minProperties: 1`; `keys` → array of enum of the category's keys; `limit` → integer ≥ 1; `category` → `{"const": slug}`; English one-line descriptions (labels/units may go into property `description`);
  - unknown category → `ValueError` (programming error, not model input).

### 8. Smoke on the real data (throwaway snippet, not committed)

`refresh_filters` on `data/db/catalog.db`; `run_tool("search_with_filters", {"category": "gpu", "filters": {"gpu_model": {"$in": ["rtx 5070", "RTX 5070 Ti"]}}}, ctx)` → `found`, count 16; `get_products` same filters → 16 ids, in-stock ones first; `{"gpu_model": {"$eq": "5070"}}` → `invalid` with suggest containing `RTX 5070`; motherboard `{"socket": {"$eq": "AM4"}, "memory_type": {"$eq": "DDR4"}, "price": {"$lte": 13000}}` → `found`.

### 9. Docs (`documentation.mdc`, Russian) — `manuals/architecture.md`

- «Инструменты поиска»: replace the S0 text — `get_all_filters` / `refresh_filters` (фильтры из БД, цена как фильтр, пересчёт при старте и после импорта), four tools and their statuses, ids ordered in stock first, no nearest match (agent asks to refine), `run_tool` / `tool_schemas`.
- «База данных и таксономия»: taxonomy logic now lives in `src/catalog/filters.py`; `dev` CLI only writes the snapshot.
- «Потоки данных»: app flow `refresh_filters` → tools → `validate_filters` → query → ids.
- No new folders → tree unchanged. No config/env changes → `configuration_guide.md` / `quickstart.md` unchanged (the `taxonomy` command stays).

### 10. Gates and handoff

- `scripts/dev/check.sh` (ruff, mypy, bandit, tests). Existing S0 tests that assert the old taxonomy shape (TAX-2/3/5, VAL-* building a `TaxAttribute` without `ops`) may fail — do **not** edit tests; list the failures and their cause in the handoff, @Tester updates them. Everything else must stay green.
- Append `<date> READY_FOR_TEST — S1: …` to `agent_docs/progress/stage_1.md` (smoke results, gate results, expected S0 test failures).

## Amendment 1 (2026-10-09, user decision after test_1)

`invalid` results keep every key of the tool's shape: `count: null` (search / options / products), `truncated: null` (products), `product_count: null` and `label: null` (filters_by_category); `applied {}`, `ids []`, `options []`, `filters []`; `category` = given string or `null`. Change `invalid_*` builders in `src/catalog/executor.py` and the result models in `src/catalog/schemas.py` (`count: int | None`, `truncated: bool | None`, `product_count: int | None`). Contract → `tools_api.md` § Invalid result shape.

## Acceptance criteria

- [AC-1] `get_all_filters(session)` returns the taxonomy dict from the DB only (no YAML), with `ops` per attribute and a `price` filter per category; `refresh_filters` returns a valid `Taxonomy`; `dev.catalog_build taxonomy` writes the same dict (no duplicated computation in `dev/`).
- [AC-2] Validator: ops from `attr.ops`; price `$gte`/`$lte` only, ≥ 0; `suggest` for `unknown_value` / `unknown_key`; never raises.
- [AC-3] `search_with_filters` / `get_options` / `get_products` / `filters_by_category` return the contract shapes and statuses; price and multi-value `$in` work; ids are DB ids ordered in stock → on order → out of stock → price → id.
- [AC-4] `run_tool` never raises on bad input (unknown tool, bad JSON, wrong types, validator errors); `tool_schemas` builds category-specific schemas as in step 7.
- [AC-5] `taxonomy.json` rebuilt; manuals updated; lint/type/security green; no changes to tests, config, deps.
