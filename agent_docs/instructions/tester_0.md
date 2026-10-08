# Tester instructions — Stage 0, part B (DB, import, taxonomy, filter search)

Status: INSTRUCTIONS_READY (2026-10-08). Start when `agent_docs/progress/stage_0.md` has `READY_FOR_TEST — S0-B`. Plan → `agent_docs/plans/stage_0.md` §10. Contracts → `agent_docs/contracts/db_schema.md`, `agent_docs/contracts/taxonomy.md`. Run mode: default sandbox (all tests offline).

## Context

@Coder built (see `agent_docs/instructions/coder_0.md`): `src/core/settings.py`, `src/db/{orm,session}.py`, `alembic/` + `alembic.ini`, `dev/catalog_build/importer.py` (`run_import`, CLI `import`), `dev/catalog_build/taxonomy_build.py` (`build_taxonomy`, `write_taxonomy`, CLI `taxonomy`), `src/catalog/taxonomy.py` (`load_taxonomy`, `validate_filters`), `src/catalog/query.py` (`find_products`, `count_products`, `build_query`). S0-A tests already exist in `tests/integration/test_catalog_build.py` and `tests/unit/test_catalog_build_units.py` — keep them green, do not rewrite.

Rules:
- Real data: the tracked `data/catalog_ready/*.csv` + `config/categories/*`. No synthetic catalog except small edited copies of real CSV in `tmp_path` for error / soft-delete cases.
- Never touch `data/db/catalog.db` or `data/taxonomy/`: every test DB is `sqlite:///<tmp_path>/catalog.db`; migrations via the alembic API (`Config(PROJECT_ROOT / "alembic.ini")`, `cfg.attributes["db_url"] = url`, `command.upgrade(cfg, "head")`); taxonomy via `write_taxonomy(..., tmp_path)`.
- Oracle = plain `csv` reading of `data/catalog_ready/<slug>.csv` in test helpers (no imports from `dev/catalog_build/extract.py` / `importer.py` for expected values).
- Put shared fixtures in `tests/integration/conftest.py`: session-scoped migrated + imported DB (`engine`, `session`), session-scoped taxonomy (`tax`, built once into a tmp dir), CSV oracle helpers (`csv_rows(slug)`, `oracle(slug, predicate) -> set[source_id]`). Tests that mutate the DB build their own DB in `tmp_path`.

Write scope: `tests/unit/`, `tests/integration/`, `tests/fixtures/` (if needed); report `agent_docs/reports/test_0.md`; progress line. Do not edit `src/`, `dev/`, `config/`, `alembic/`.

## Test cases

### `tests/integration/test_db_schema.py`

- [DB-1] `upgrade head` on an empty tmp DB creates `categories`, `attributes`, `products`, `product_attributes`, `alembic_version`.
- [DB-2] After upgrade, `alembic check` (`command.check(cfg)`) raises nothing — ORM and migration agree.
- [DB-3] `downgrade base` then `upgrade head` succeeds; after downgrade only `alembic_version` remains.
- [DB-4] FK pragma is on via `make_engine`: inserting a `product_attributes` row with a non-existent `product_id` fails with `IntegrityError`.
- [DB-5] Check constraints: `availability='sold'`, attribute `type='date'`, `origin='ai'` each fail with `IntegrityError`.

### `tests/integration/test_db_import.py`

- [IMP-1] Per category, non-deleted products in the DB = CSV rows (cpu 62, gpu 105, motherboard 202, ram 283, storage 347; total 999); `source_id` sets equal.
- [IMP-2] For every attribute: number of `product_attributes` rows = non-empty CSV cells in its column (`<key>` or `<key>_<unit>`).
- [IMP-3] Sample 20 products per category (fixed seed): `name`, `name_raw`, `model_code` (empty → NULL), `price` (`Decimal` equal to the CSV text, e.g. `Decimal("2490.00")`), `availability`, `section_path`, `price_list_date`, `source == "1sm_price.xlsx"` match the CSV; numeric values: `value_num == float(cell)`, `value_str == cell`, `unit == attributes.unit`; bool: `value_str in {"true","false"}`, `value_num in {0,1}`.
- [IMP-4] `categories.slug_alt`, `attributes.key_alt`, `agent_filterable`, `applies_when`, `unit` equal the category YAML (read with `yaml.safe_load`).
- [IMP-5] Origin: rows with `origin='llm'` per category = cpu 48, gpu 44, motherboard 1, storage 3, and each corresponds to an entry in `<slug>.fill.yaml`; all other rows `origin='rule'`.
- [IMP-6] Idempotence: second `run_import` → every category `inserted=0, updated=0, restored=0`; `imported_at` of all products unchanged; row counts unchanged.
- [IMP-7] Soft delete (own tmp DB, CSV dir copied to `tmp_path`, one row removed from `gpu.csv`): `missing="keep"` → product still `is_deleted=False`, listed in stats `missing`; `missing="mark-deleted"` → exactly that product `is_deleted=True`, its values kept, other categories untouched; restoring the row and importing again → `is_deleted=False`, `restored=1`.
- [IMP-8] Contract errors (each on a fresh tmp DB with an edited CSV copy) raise `CatalogBuildError` mentioning the `source_id` or column, and leave that category with no partial writes (category product count unchanged versus before the call): extra column; missing attribute column; availability `sold`; non-numeric `vram_gb` value; bool value `yes`.
- [IMP-9] Import into a DB without migrations raises `CatalogBuildError` with the `alembic upgrade head` hint.
- [IMP-10] Price change: edit one price in a CSV copy, re-import → `updated=1`, new `Decimal` price stored, `imported_at` of that row changed, others unchanged.

### `tests/integration/test_taxonomy.py`

- [TAX-1] Two `write_taxonomy` runs on the same DB give byte-identical `taxonomy.json`; `taxonomy.sha256` = sha256 of the JSON bytes; the file loads with `load_taxonomy`.
- [TAX-2] Per category `attributes` keys = YAML keys with `agent_filterable: true` (same order); `card_attributes` = the rest; `product_count` = CSV rows.
- [TAX-3] Every `values[].count` = `count_products(session, slug, {key: {"$eq": value}})` (values passed through `validate_filters` first); enum values sorted by count desc then value; num values ascending, `range.min/max` = first/last value; integer-valued numbers are JSON ints.
- [TAX-4] Value sets equal the oracle: distinct non-empty CSV cells per agent-filterable column (numbers compared as floats).
- [TAX-5] Reachability (contract): for every product, the filter of all its agent-filterable values (`$eq` each) passes `validate_filters` and `find_products` returns that product.
- [TAX-6] Deleted products excluded: in an own tmp DB mark one product deleted via `run_import(..., missing="mark-deleted")` on a CSV copy without it, rebuild → `product_count` −1 and the affected value counts −1.

### `tests/unit/test_taxonomy_validator.py`

Use a small `Taxonomy` built in the test from the real `taxonomy` shape (one category, an enum, a num, a bool attribute) — or load the session taxonomy if you place it in integration; either way cover:

- [VAL-1] Valid filters → `ok`, enum value returned in canonical spelling (`"rtx 5060 ti"` → `"RTX 5060 Ti"`, extra spaces collapsed), numbers as float, bool `"true"` → `True`.
- [VAL-2] `unknown_category` with allowed slugs; `unknown_key` with allowed agent keys; a `card_attributes` key (e.g. `bus_width`) → `unknown_key`.
- [VAL-3] `bad_op`: `$gte` on enum, `$like` anywhere; allowed ops listed.
- [VAL-4] `bad_type`: text for num, list for `$eq`, scalar or empty list for `$in`, `True` for num.
- [VAL-5] `unknown_value`: enum value not in values (allowed = values); num `$eq` / `$in` not in values; num `$gte` / `$lte` with any number (e.g. 3) → ok.
- [VAL-6] Several errors in one call are all returned; several ops on one key (`{"$gte": 8, "$lte": 16}`) → ok.
- [VAL-7] Never raises: `None`, non-dict filters, nested garbage → errors, no exception.

### `tests/integration/test_catalog_search.py` — "find products like a shop user"

For each scenario: validate filters with the session taxonomy → `find_products` → compare the `source_id` set with the CSV oracle; assert the expected set is non-empty (unless the case is the empty one) and results are sorted by price then `source_id`. Use `pytest.mark.parametrize` with readable ids. Minimum set:

- [SRCH-cpu-1] `{socket: AM5, cores: {$gte: 8}}`; [SRCH-cpu-2] `{brand: Intel, integrated_graphics: false}`; anchor `{socket: LGA1151}` contains `068336`.
- [SRCH-gpu-1] `{gpu_model: "RTX 5060 Ti", brand: MSI}` contains `117290`; [SRCH-gpu-2] `{gpu_vendor: AMD, vram: {$gte: 16}}`.
- [SRCH-mb-1] `{socket: LGA1700, form_factor: mATX, memory_type: DDR5}` contains `112313`; [SRCH-mb-2] `{platform: AMD, chipset: {$in: [B650, B850]}, memory_slots: 4}`.
- [SRCH-ram-1] `{memory_type: DDR5, form_factor: DIMM, capacity: {$gte: 32}}`; [SRCH-ram-2] `{memory_type: DDR4, frequency: 3200, modules: 2}`; anchor `{brand: Kingston, memory_type: DDR5, capacity: 32, frequency: 5200}` contains `104924`.
- [SRCH-sto-1] `{storage_type: SSD, interface: "PCIe 4.0", capacity: {$gte: 1000, $lte: 2000}}` contains `104260`; [SRCH-sto-2] `{storage_type: HDD, form_factor: '2.5"'}` contains `092415`; [SRCH-sto-3] `applies_when`: `{rpm: 7200}` returns only HDD rows.
- [SRCH-empty] a valid combination with no products (e.g. gpu `{gpu_model: "GT 210", vram: {$gte: 16}}`) → `[]` and `count_products == 0`.
- [SRCH-count] for every scenario `count_products == len(find_products(...))`; `limit=3` returns the 3 cheapest.

Adjust a scenario only if the oracle shows it is empty on the real data (record the replacement in the report); never change expected values to match the code.

## Commands

```
source scripts/dev/env.sh
uv run --locked pytest tests/integration tests/unit -q
scripts/dev/check.sh
```

## Done

- All cases above implemented with their `[ID]` in the test name or docstring; `scripts/dev/check.sh` green, or failures reported.
- `agent_docs/reports/test_0.md`: per ID pass/fail, expected vs actual for failures, the @Coder action needed, commands + exit codes.
- Append `TEST_PASS` or `TEST_FAIL` (with a one-line reason) to `agent_docs/progress/stage_0.md`; Russian verdict to the user.
