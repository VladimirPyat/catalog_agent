# Contract: db_schema

Status: APPROVED (user ✅ 2026-10-08 with edits) — built in S0-B.
Changelog:
- S0 draft (2026-10-08).
- S0 edits (2026-10-08, user): `sort_order` dropped; `source` = price-list file name; `name` vs `name_raw` clarified; price `Numeric(12,2)`; aliases `slug_alt` / `key_alt`; soft delete `products.is_deleted`; import flag for products missing from a new price list.

- S0 pass 5 (2026-10-08, planner): `origin` is derived from `config/categories/<slug>.fill.yaml` (the extract report lives in an ignored folder); import options `--csv-dir`, `--db-url`; import requires the schema at alembic head.

- Purpose: storage of the catalog for the executor (S1) and the taxonomy builder; one EAV model for all categories (D-004), so a new category needs config only (D-012).
- Producer: S0-B import (`dev/catalog_build import`) from `data/catalog_ready/<slug>.csv` + `config/categories/<slug>.yaml` + `<slug>.fill.yaml` (origin: a non-empty cell whose value equals a fill entry for the same `source_id` + `key` → `llm`, otherwise `rule`; `manual` is reserved). Consumers: `src/catalog` (taxonomy loader, validator, executor), eval.
- Engine: SQLAlchemy 2.x ORM in `src/db/`, alembic migrations in `alembic/`, `DATABASE_URL` (default `sqlite:///data/db/catalog.db`). Portable SQL only, so Postgres = URL change. SQLite: `PRAGMA foreign_keys=ON` on connect.

## Tables

### categories

| Column | Type | Null | Notes |
|---|---|---|---|
| id | integer PK | no | |
| slug | varchar(32) | no | unique; `gpu`, `cpu`, `motherboard`, `ram`, `storage` |
| slug_alt | JSON (list of str) | no | aliases for the LLM, e.g. `["процессор", "ЦП", "проц", "CPU"]`; `[]` if none |
| label | varchar(100) | no | `Процессоры` |

### attributes (attribute definitions)

| Column | Type | Null | Notes |
|---|---|---|---|
| id | integer PK | no | |
| category_id | FK → categories.id | no | on delete cascade |
| key | varchar(50) | no | `socket`; unique with `category_id` |
| key_alt | JSON (list of str) | no | aliases, e.g. `base_clock` → `["частота", "тактовая частота", "GHz"]`; `[]` if none |
| label | varchar(100) | no | Russian label |
| type | varchar(8) | no | `enum` \| `num` \| `str` \| `bool` (check constraint) |
| unit | varchar(16) | yes | canonical unit for `num` (`GB`, `GHz`, `MHz`, `W`, `MB/s`, `rpm`, `bit`) |
| agent_filterable | boolean | no | true → in the agent's taxonomy view and tool schemas |
| applies_when | JSON | yes | e.g. `{"storage_type": "SSD"}`; null = all products of the category |

Aliases are authored in `config/categories/<slug>.yaml` (`slug_alt` at the top, `key_alt` per attribute) and copied by the import. Synonyms of enum **values** (`нвидиа` → `NVIDIA`, `видюха 5070` → `RTX 5070`), thresholds, important/refiner roles and relax order stay in the category config (taxonomy input), not in the DB.

### products

| Column | Type | Null | Notes |
|---|---|---|---|
| id | integer PK | no | stable across re-imports |
| category_id | FK → categories.id | no | |
| source | varchar(200) | no | price-list file name of the last import, `1sm_price.xlsx` |
| source_id | varchar(32) | no | shop item id `068336`; **unique** (one shop in MVP; a second supplier would add a `supplier` column to the key) |
| name | varchar(500) | no | display name: the price-list line without the shop id and vendor code, see below |
| name_raw | text | no | full original line, kept for full-text search later (S5+) |
| model_code | varchar(200) | yes | vendor code from the last `[...]` |
| price | Numeric(12, 2) | no | rubles with kopecks; Python `Decimal` |
| availability | varchar(16) | no | `in_stock` \| `out_of_stock` \| `on_order` (check constraint) |
| section_path | varchar(300) | no | |
| price_list_date | date | no | |
| is_deleted | boolean | no | default false; true = absent from the latest price list (soft delete); the executor and taxonomy ignore such rows |
| imported_at | datetime (UTC) | no | updated only when another column of the row changed |

`name` vs `name_raw` example:
- `name_raw`: `<068336> Процессор LGA 1151 Intel  Pentium G4400 (3.3/3Mb/54W/HD510/2C2T) OEM [CM8066201927306 S R2DC]`
- `name`: `Процессор LGA 1151 Intel Pentium G4400 (3.3/3Mb/54W/HD510/2C2T) OEM` — shop id `<…>` and trailing `[code]` removed, double spaces collapsed, sort artefacts fixed (`.8Gb` → `8Gb`, `. 500Gb` → `500Gb`). Nothing else is shortened; the short "model" is a separate attribute where it exists (`cpu.model` = `Pentium G4400`).

`brand` is a regular attribute (D-021, user ✅ Q14).

### product_attributes (EAV values)

| Column | Type | Null | Notes |
|---|---|---|---|
| id | integer PK | no | |
| product_id | FK → products.id | no | on delete cascade |
| attribute_id | FK → attributes.id | no | on delete cascade; unique with `product_id` |
| value_str | varchar(200) | yes | normalised text for `enum`/`str`; `true`/`false` for `bool`; printed number for `num` |
| value_num | float | yes | number for `num` (canonical unit); 1/0 for `bool`; null for `enum`/`str` |
| unit | varchar(16) | yes | copy of `attributes.unit` for `num` (D-004) |
| origin | varchar(8) | no | `rule` \| `llm` \| `manual` (check constraint) |

Unknown value → no row (never a placeholder).

### Indexes

- `products (category_id, is_deleted, availability)`, `products (category_id, price)`.
- `product_attributes (attribute_id, value_str)`, `product_attributes (attribute_id, value_num)`.
- Unique: `categories.slug`, `attributes (category_id, key)`, `products.source_id`, `product_attributes (product_id, attribute_id)`.

Tag tables (`tags`, `product_tags`, `tag_rules`) come with a later migration in S5 (D-018).

## Import / update (S0-B dev script)

```
uv run --locked python -m dev.catalog_build import [--category SLUG] [--missing keep|mark-deleted] [--csv-dir DIR] [--db-url URL]
```

- Defaults: `--csv-dir data/catalog_ready`, `--db-url` from `DATABASE_URL` (settings). The schema must already be at alembic head (`uv run --locked alembic upgrade head`); otherwise the import stops with a hint.

- Per category, one transaction: upsert `categories` and `attributes` from config; upsert `products` by `source_id` (a returning product gets `is_deleted = false`); replace its `product_attributes` rows.
- Products of the category that are in the DB but not in the CSV:
  - `--missing keep` (default): left untouched; listed in the import summary.
  - `--missing mark-deleted`: `is_deleted = true` (values kept).
  - No hard delete in the script (destructive ops need explicit human action).
- Type check: `num` must parse; `enum` must be in `allowed` when defined; failure → that category aborts with the row id.
- Idempotent: a second import of the same CSV changes nothing.

## Errors

- CSV column without an attribute definition, or a defined attribute without a CSV column → import error.
- Unknown availability code → import error.

## Success check (S0-B)

- `alembic upgrade head` on an empty DB; per category DB rows (`is_deleted = false`) = CSV rows; value counts per key = non-empty CSV cells; re-import → no changes; `--missing mark-deleted` on a CSV with one row removed marks exactly that row; every `agent_filterable` value reachable (taxonomy test).

## Open points

- Post-MVP: price history / several suppliers (`supplier` column in the product key, `price_lists` table).
