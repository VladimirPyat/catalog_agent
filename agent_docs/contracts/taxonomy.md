# Contract: taxonomy

Status: STABLE (built S0-B, extended and tested S1 — `TEST_PASS` 2026-10-09). S2 may add value synonyms; S5 tags.
Changelog:
- Architect v3 draft.
- S0 pass 5 (2026-10-08): JSON shape, hash, validator input/output, reachability definition. Value synonyms, important/refiner roles, thresholds and relax order are deferred to S1/S2 (added as optional fields then, no breaking change).
- S1 pass 1 (2026-10-08, proposal — pending user ✅, stage_1.md Q1): additive — per category `price_range` and `search` {max_ok, refiners, relax_order}; validator error item gets `suggest`. See § S1 additions.
- S1 pass 2 (2026-10-09, proposal — pending ✅): user workflow — `search` block dropped; `price` becomes a pseudo-attribute in every category; `ops` per attribute; taxonomy built by runtime `get_all_filters`. Replaces pass 1 additions.
- S1 pass 3 (2026-10-09): user ✅ Q1 — S1 additions approved (recomputed at app start / after import); built in S1 Phase B.
- STABLE (2026-10-09): S1 additions implemented (`src/catalog/filters.py`, validator `ops` / price / `suggest`) and tested (FLT-1…4, TAX-1…7, VAL-*, VS-1…4; S1 `TEST_PASS`). Validator also returns `bad_type` for non-finite or overflowing numbers on any `num` filter.

- Purpose: the only view of the catalog the LLM gets, and the rulebook the validator applies to tool-call filters.
- Producer: `python -m dev.catalog_build taxonomy` (S0-B) from the DB (`is_deleted = false` only) + `config/categories/<slug>.yaml`. Consumers: `src/catalog/taxonomy.py` (loader + validator), agent prompt (S2), eval (S4).

## Files

- `data/taxonomy/taxonomy.json` — UTF-8, `ensure_ascii=False`, `indent=2`, keys in the order below, deterministic (same DB → byte-identical file; no timestamps).
- `data/taxonomy/taxonomy.sha256` — hex sha256 of `taxonomy.json` bytes + `\n`.

## JSON shape

```json
{
  "version": 1,
  "source": "1sm_price.xlsx",
  "price_list_date": "2026-10-06",
  "categories": [
    {
      "slug": "gpu",
      "label": "Видеокарты",
      "slug_alt": ["видеокарта", "видюха", "GPU"],
      "product_count": 105,
      "attributes": [
        {
          "key": "gpu_model", "label": "Видеочип", "key_alt": ["чип", "модель GPU"],
          "type": "enum", "unit": null, "applies_when": null,
          "values": [{"value": "RTX 5060", "count": 14}, {"value": "RTX 5060 Ti", "count": 12}]
        },
        {
          "key": "vram", "label": "Объём памяти", "key_alt": ["память", "VRAM"],
          "type": "num", "unit": "GB", "applies_when": null,
          "range": {"min": 1, "max": 32},
          "values": [{"value": 8, "count": 41}, {"value": 16, "count": 30}]
        }
      ],
      "card_attributes": [{"key": "bus_width", "label": "Шина памяти", "unit": "bit"}]
    }
  ]
}
```

Rules:
- `categories` in config order (`cpu`, `gpu`, `motherboard`, `ram`, `storage` — sorted by slug); `attributes` in category-config order.
- `attributes` = only `agent_filterable: true`; `card_attributes` = the rest (shown on product cards, never in tool schemas).
- `enum` / `str` / `bool`: `values` = distinct values with product counts, sorted by count desc, then value asc. `bool` values are JSON `true` / `false`.
- `num`: `range` {min, max} over present values + `values` (all distinct numbers, ascending, with counts). Numbers are JSON numbers; integers without `.0`.
- `applies_when` copied from config (`{"storage_type": ["SSD"]}`) or `null`.
- `product_count` = non-deleted products of the category.
- Every `count` = number of non-deleted products whose value equals `value`.

## Validator (`src/catalog/taxonomy.py`)

- Input: `category` (slug) + `filters` `{key: {op: value}}`; ops `$eq`, `$in` (list) for every type; `$gte`, `$lte` only for `num`. Several ops on one key are allowed (`{"$gte": 8, "$lte": 16}`).
- Output: `ok` with normalised filters (canonical spelling of enum values, numbers as float), or `errors` — list of `{field, reason, allowed}`:
  - unknown category → `field: "category"`, allowed = slugs;
  - unknown key (incl. `card_attributes`) → `field: <key>`, `reason: unknown_key`, allowed = agent keys of the category;
  - unknown op or op not valid for the type → `reason: bad_op`, allowed = valid ops;
  - enum/str/bool value not in `values` (case-insensitive, whitespace-collapsed match) → `reason: unknown_value`, allowed = `values`;
  - `num` with `$eq` / `$in` not in `values` → `reason: unknown_value`, allowed = `values`; `$gte` / `$lte` accept any number (nearest match is S1);
  - value of wrong type (text for `num`, list for `$eq`, scalar for `$in`) → `reason: bad_type`.
- Pure function: no DB access, no exceptions for bad input (errors are data for the model).

## S1 additions (STABLE 2026-10-09)

- Single source: runtime `get_all_filters(session)` (`src/catalog/filters.py`, contract `tools_api`) computes the `categories` array from the DB; `dev.catalog_build taxonomy` writes `taxonomy.json` = that output + header (snapshot for prompt, hash, eval). Build logic moves from `dev/catalog_build/taxonomy_build.py` into the runtime function; output stays byte-identical except the additions below.
- Price filter: each category's `attributes` ends with a pseudo-attribute built from `products.price`: `{"key": "price", "label": "Цена", "key_alt": ["цена", "стоимость", "бюджет"], "type": "num", "unit": "RUB", "applies_when": null, "ops": ["$gte", "$lte"], "range": {"min": 2990, "max": 884799}, "values": []}`. For the tools it is a normal filter; the executor maps it to the product column.
- Every attribute gets `ops` (allowed operators): `num` → `["$eq", "$in", "$gte", "$lte"]`, others → `["$eq", "$in"]`, price → `["$gte", "$lte"]`.
- Validator: `price` accepts `$gte` / `$lte` with any number ≥ 0; `$eq` / `$in` → `bad_op`. Error item gets `suggest` = up to 3 closest items of `allowed` (`rapidfuzz` `WRatio` ≥ 60; for `unknown_key` matched against `key` + `key_alt`; ties → higher count, then value), `[]` when none. Still pure, never raises.
- Runtime order without config: categories by slug; attributes by `attributes.id` (= config order of the first import; an attribute added later goes last); the dev wrapper still checks DB attributes = config keys.
- Refresh entry point: `refresh_filters(session) -> Taxonomy` (validated model of `get_all_filters`) — called at app start and after a catalog import; no runtime file read needed (`load_taxonomy` stays for the snapshot).
- Success-check exceptions: `price` has no `values`, so the count and reachability checks skip it (range = DB min/max instead).

## Success check

- Every `values[].count` equals a DB count for `category + {key: {$eq: value}}`.
- Reachability: for every non-deleted product, the filter built from all its agent-filterable values (`$eq` each) passes the validator and returns that product.
- Unknown category / key / value / op are rejected with the allowed list.

## Open points

- S2 (2026-10-10): prompt gets `category_list` (slug, label, slug_alt, product_count) and per-category filter attrs for the locked slug; enriching empty `slug_alt` / value synonyms optional. S5: tags.
