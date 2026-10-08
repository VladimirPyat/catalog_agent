# Contract: taxonomy

Status: APPROVED (user ✅ 2026-10-08, Q17–Q18) — built in S0-B.
Changelog:
- Architect v3 draft.
- S0 pass 5 (2026-10-08): JSON shape, hash, validator input/output, reachability definition. Value synonyms, important/refiner roles, thresholds and relax order are deferred to S1/S2 (added as optional fields then, no breaking change).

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

## Success check

- Every `values[].count` equals a DB count for `category + {key: {$eq: value}}`.
- Reachability: for every non-deleted product, the filter built from all its agent-filterable values (`$eq` each) passes the validator and returns that product.
- Unknown category / key / value / op are rejected with the allowed list.

## Open points

- S1: query tools and statuses (`tools_api`). S2: how much of the file goes into the prompt; value synonyms (`нвидиа` → `NVIDIA`). S5: tags.
