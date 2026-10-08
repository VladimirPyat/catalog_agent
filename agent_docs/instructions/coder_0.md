# Coder instructions — Stage 0, part B (DB, import, taxonomy, filter query)

Status: INSTRUCTIONS_READY (2026-10-08). Plan → `agent_docs/plans/stage_0.md` §10 (Q16–Q18 approved). Contracts → `agent_docs/contracts/db_schema.md` (APPROVED), `agent_docs/contracts/taxonomy.md` (APPROVED). Run mode: the default sandbox is enough (no network, no containers).

## Context

S0-A is done: `dev/catalog_build/` builds `data/catalog_ready/<slug>.csv` (999 rows, tracked) from the price list; category configs in `config/categories/<slug>.yaml`, LLM fills in `<slug>.fill.yaml`. Read before coding: `dev/catalog_build/schemas.py` (`load_category`, `load_fill`, `AttributeCfg.column`, `CategoryConfig`), `dev/catalog_build/__main__.py` (CLI style, `CatalogBuildError` → exit 1), `dev/catalog_build/text.py` (`read_csv`, `parse_number`), one CSV and one category YAML.

Write scope: `src/core/`, `src/db/`, `src/catalog/`, `alembic/`, `alembic.ini` (project root), `dev/catalog_build/`, `scripts/dev/env.sh`, `scripts/dev/_targets.sh`, `pyproject.toml` tool sections only, `manuals/`. Do not touch `tests/`, `config/categories/*`, `data/catalog_ready/*.csv`, dependencies, `uv.lock`. All packages needed are installed (sqlalchemy 2.x, alembic, pydantic-settings, pyyaml).

Conventions: docstrings in Russian, comments/identifiers in English; type hints everywhere (mypy clean); no magic paths in code except defaults next to the settings / `dev/catalog_build/__init__.py` constants; fail fast with `source_id` + column in error messages. `src/` never imports `dev`, `tests`, `scripts`.

## Steps

### 1. Python path for `src`

- `scripts/dev/env.sh`: export `PYTHONPATH="$PROJECT_ROOT/src:$PROJECT_ROOT"` (prepend to an existing value if set). After `source scripts/dev/env.sh`, `uv run --locked python -m dev.catalog_build …` and `uv run --locked alembic …` resolve `core`, `db`, `catalog`.
- `scripts/dev/_targets.sh`: add `alembic` to `CODE_TARGETS` when the folder exists (ruff only; mypy targets stay `src dev`).
- If mypy reports duplicate-module / module-path errors for `src/`, fix it in `[tool.mypy]` (`mypy_path = "src"`, `explicit_package_bases = true`) — not with ignores.

### 2. Settings — `src/core/__init__.py`, `src/core/settings.py`

- `PROJECT_ROOT = Path(__file__).resolve().parents[2]`.
- `class Settings(BaseSettings)`: `database_url: str = "sqlite:///data/db/catalog.db"`; `model_config = SettingsConfigDict(env_file=PROJECT_ROOT / ".env", env_file_encoding="utf-8", extra="ignore")`. Agents never open `.env`; the app may load it.
- `get_settings() -> Settings` (cached with `functools.lru_cache`).
- `resolve_db_url(url: str) -> str`: for `sqlite:///<relative path>` return the absolute path under `PROJECT_ROOT`; `sqlite:////abs`, `sqlite://` (memory) and non-SQLite URLs unchanged.

### 3. ORM — `src/db/__init__.py`, `src/db/orm.py`

SQLAlchemy 2.x declarative (`DeclarativeBase`, `Mapped`, `mapped_column`), exactly the four tables of `db_schema`:

- `Category` (`categories`): `id`, `slug` String(32) unique, `slug_alt` JSON not null, `label` String(100).
- `Attribute` (`attributes`): `id`, `category_id` FK ondelete CASCADE, `key` String(50), `key_alt` JSON, `label` String(100), `type` String(8) + `CheckConstraint("type IN ('enum','num','str','bool')")`, `unit` String(16) nullable, `agent_filterable` Boolean, `applies_when` JSON nullable; `UniqueConstraint(category_id, key)`.
- `Product` (`products`): `id`, `category_id` FK, `source` String(200), `source_id` String(32) unique, `name` String(500), `name_raw` Text, `model_code` String(200) nullable, `price` `Numeric(12, 2, asdecimal=True)`, `availability` String(16) + check `IN ('in_stock','out_of_stock','on_order')`, `section_path` String(300), `price_list_date` Date, `is_deleted` Boolean default/server_default false, `imported_at` DateTime(timezone=True) (UTC, set by the importer).
- `ProductAttribute` (`product_attributes`): `id`, `product_id` FK ondelete CASCADE, `attribute_id` FK ondelete CASCADE, `value_str` String(200) nullable, `value_num` Float nullable, `unit` String(16) nullable, `origin` String(8) + check `IN ('rule','llm','manual')`; `UniqueConstraint(product_id, attribute_id)`.
- Indexes: `ix_products_cat_deleted_avail (category_id, is_deleted, availability)`, `ix_products_cat_price (category_id, price)`, `ix_pa_attr_str (attribute_id, value_str)`, `ix_pa_attr_num (attribute_id, value_num)`.
- Relationships: `Category.attributes`, `Product.category`, `Product.values` (cascade delete-orphan), `ProductAttribute.attribute`.
- Give every constraint and index an explicit name (`MetaData(naming_convention=…)` on `Base`) so SQLite batch migrations and autogenerate compare cleanly.

### 4. Engine and session — `src/db/session.py`

- `make_engine(url: str | None = None) -> Engine`: `url` defaults to `get_settings().database_url`, passed through `resolve_db_url`; for file SQLite create the parent directory; for SQLite register a `connect` event that runs `PRAGMA foreign_keys=ON`.
- `make_session_factory(engine) -> sessionmaker[Session]` (`expire_on_commit=False`).

### 5. Alembic — `alembic.ini`, `alembic/env.py`, `alembic/script.py.mako`, `alembic/versions/0001_initial.py`

- `alembic.ini` in the project root: `script_location = alembic`, `prepend_sys_path = src`, empty `sqlalchemy.url`, standard logging sections.
- `env.py`: URL priority — `context.get_x_argument(as_dictionary=True).get("db_url")` → `config.attributes.get("db_url")` (tests pass it programmatically) → `get_settings().database_url`; always via `resolve_db_url`. Use `make_engine` (so the FK pragma is on). `target_metadata = Base.metadata`, `render_as_batch=True`, `compare_type=True`. Online and offline modes.
- `0001_initial.py` (revision id `0001`): creates the four tables, constraints and indexes; `downgrade` drops them in reverse order. Autogenerate it against an empty tmp DB, then review by hand (JSON, Numeric, server defaults, names).
- Check by hand: `uv run --locked alembic -x db_url=sqlite:///data/tmp/s0b_check.db upgrade head`, then `uv run --locked alembic -x db_url=sqlite:///data/tmp/s0b_check.db check` → "No new upgrade operations detected". Move the scratch DB to `.trash/` afterwards.

### 6. Importer — `dev/catalog_build/importer.py` + CLI `import`

Per `db_schema` § Import / update and stage_0.md §10.2:

- `run_import(engine, csv_dir: Path, categories: list[str] | None, missing: Literal["keep", "mark-deleted"]) -> dict[str, ImportStats]`.
- Before anything: the DB must be at alembic head — compare `alembic_version` with `ScriptDirectory.from_config(Config(PROJECT_ROOT / "alembic.ini")).get_current_head()`; mismatch / missing table → `CatalogBuildError("DB schema is not at head; run: uv run --locked alembic upgrade head")`.
- Categories: default = all `category_slugs()`; each category in its own transaction (`with session.begin()`); any error rolls that category back and raises `CatalogBuildError` (earlier categories stay committed).
- Header check: CSV columns must be exactly `BASE_COLUMNS` + `[a.column for a in cfg.attributes]` (set equality, report extra/missing).
- Upsert `Category` (slug, slug_alt, label) and `Attribute` rows (key_alt, label, type, unit, agent_filterable, applies_when as dict of lists or null) from the config. Attributes in the DB but no longer in config → error (no silent delete).
- Products: upsert by `source_id`. Compare all product columns (`category_id, source, name, name_raw, model_code or None, price Decimal, availability, section_path, price_list_date, is_deleted=False`) and the value set (attribute_id, value_str, value_num, unit, origin); update only when something differs, then set `imported_at = datetime.now(UTC)`; replace value rows only when the value set differs. A returning product (`is_deleted` true → false) counts as `restored`.
- Value mapping per §10.2: `num` → `parse_number` → `value_num=float`, `value_str` = CSV text, `unit` = attribute unit; `bool` → only `true`/`false` (else error), `value_num` 1.0/0.0; `enum`/`str` → `value_str`, enum must be in `allowed` if the attribute defines it. Empty cell → no row. `availability` outside the three codes → error. `price` → `Decimal`, `price_list_date` → `date.fromisoformat`.
- Origin: `llm` if `(source_id, key)` has an entry in `load_fill(<slug>.fill.yaml)` and the CSV cell equals `to_cell(entry.value)`-style text (compare as the same printed form; for num compare numerically); else `rule`.
- Missing products (category rows in DB, `is_deleted = false`, not in CSV): `keep` → untouched, ids listed in stats; `mark-deleted` → `is_deleted = True`, `imported_at` updated, values kept.
- `ImportStats`: `rows, inserted, updated, unchanged, restored, missing (list[str]), marked_deleted, values`.
- CLI in `__main__.py`: `import [--category SLUG]... [--missing keep|mark-deleted] [--csv-dir DIR] [--db-url URL]`; defaults `DEFAULT_FINAL_DIR`, settings URL. One summary line per category: `import  cpu  rows=62 inserted=.. updated=.. unchanged=.. restored=.. missing=.. marked_deleted=.. values=..`.

### 7. Filter query — `src/catalog/__init__.py`, `src/catalog/query.py`

Input = filters **already validated** by `validate_filters` (step 8): `{key: {op: value}}` with canonical values, numbers as float.

- `build_query(category: str, filters: Mapping[str, Mapping[str, Any]]) -> Select[tuple[Product]]`: products of the category with `is_deleted = false`; per key one `EXISTS` subquery on `product_attributes` joined to `attributes` (`attributes.key = :key`, same category) combining that key's ops with AND: enum/str/bool `$eq` → `value_str ==`, `$in` → `value_str IN`; num `$eq`/`$in` on `value_num`, `$gte` → `>=`, `$lte` → `<=`. Bool values compared via `value_str` (`"true"`/`"false"`). Type of a key comes from the `Attribute` row; unknown key → `ValueError` (validation is the caller's job). Order: `price` asc, `source_id` asc.
- `find_products(session, category, filters, *, limit: int | None = None) -> list[Product]`; `count_products(session, category, filters) -> int`.
- No statuses, options, relaxation, LLM-facing dicts — that is S1.

### 8. Taxonomy runtime — `src/catalog/taxonomy.py`

Per `taxonomy` contract:

- Pydantic models (`extra="forbid"`): `ValueCount`, `NumRange`, `TaxAttribute` (key, label, key_alt, type, unit, applies_when, values, range optional), `CardAttribute`, `TaxCategory`, `Taxonomy` (version, source, price_list_date, categories); helper `Taxonomy.category(slug) -> TaxCategory | None`.
- `load_taxonomy(path: Path) -> Taxonomy`.
- `validate_filters(tax, category, filters) -> FilterValidation` where `FilterValidation` has `ok: bool`, `filters` (normalised, only when ok), `errors: list[FilterError(field, reason, allowed)]`. Reasons exactly: `unknown_category`, `unknown_key`, `bad_op`, `bad_type`, `unknown_value`. Collect all errors, do not stop at the first. Enum/str/bool match: case-insensitive after whitespace collapse, returns canonical spelling (bool accepts JSON booleans and `"true"`/`"false"` strings, returns `True`/`False`). Num: accepts int/float (not bool, not str); `$eq`/`$in` must be in `values`; `$gte`/`$lte` any number. `$in` needs a non-empty list. Never raises on bad input.

### 9. Taxonomy build — `dev/catalog_build/taxonomy_build.py` + CLI `taxonomy`

- `build_taxonomy(session, categories_dir=CATEGORIES_DIR) -> dict` from the DB (non-deleted products only) + category configs; `write_taxonomy(data, out_dir) -> Path` writes `taxonomy.json` (`ensure_ascii=False, indent=2`, trailing `\n`) and `taxonomy.sha256` (hex + `\n`).
- Shape, order and sorting exactly per the contract. `source` and `price_list_date`: the single distinct value over non-deleted products (several → `CatalogBuildError`). Num values from `value_num`; print integers as JSON ints (`8`, not `8.0`). Counts via SQL `GROUP BY`.
- The built JSON must load with `load_taxonomy` (call it after writing; mismatch → error).
- CLI: `taxonomy [--db-url URL] [--out-dir DIR]`, default out dir `PROJECT_ROOT/data/taxonomy` (constant `DEFAULT_TAXONOMY_DIR` in `dev/catalog_build/__init__.py`). Summary line per category: attributes, card attributes, product_count.

### 10. Run on the real data

```
source scripts/dev/env.sh
uv run --locked alembic upgrade head
uv run --locked python -m dev.catalog_build import
uv run --locked python -m dev.catalog_build import          # second run: inserted=0 updated=0 everywhere
uv run --locked python -m dev.catalog_build taxonomy
```

Expected: 999 products (cpu 62, gpu 105, motherboard 202, ram 283, storage 347); origin `llm` rows cpu 48, gpu 44, motherboard 1, storage 3; `data/taxonomy/taxonomy.json` + `.sha256`. Quick smoke (throwaway snippet, not committed): `validate_filters` + `find_products` for gpu `{gpu_model: {$eq: "rtx 5060 ti"}, brand: {$eq: "msi"}}` returns `117290` among results.

### 11. Docs (`documentation.mdc`, Russian)

- `manuals/architecture.md`, «Компоненты»: fill «База данных и таксономия» (EAV tables, import with soft delete, taxonomy file + hash, validator) and «Инструменты поиска» (only `find_products` / `count_products` so far; statuses and nearest match come in S1). Update «Потоки данных» with CSV → import → DB → taxonomy. Tree: add `alembic.ini` line under the root if useful; no new folders.
- `manuals/configuration_guide.md`, «Переменные окружения»: `DATABASE_URL` (default SQLite file, how to point to another file; Postgres later). Never copy real values.
- `manuals/quickstart.md`, «Сборка каталога и базы данных»: the commands of step 10 incl. `source scripts/dev/env.sh`, `--missing mark-deleted` meaning, that `--category` works for import.

### 12. Gates and handoff

- `scripts/dev/check.sh` green (existing 133 tests must stay green; ruff incl. `alembic/`, mypy on `src dev`, bandit).
- Append to `agent_docs/progress/stage_0.md`: `<date> READY_FOR_TEST — S0-B: …` with counts from step 10 and gate results.
- Russian handoff to @Tester (what was built, commands, known limits).

## Acceptance criteria

- [AC-1] `alembic upgrade head` on an empty DB creates the schema of `db_schema`; `alembic check` reports no diff; downgrade to base works.
- [AC-2] `import` loads 999 products with the counts above; values per key = non-empty CSV cells; origin `llm` counts match the fill files; a second import changes nothing.
- [AC-3] `--missing keep|mark-deleted` behaves per contract; errors roll back only the failing category and name `source_id` + column.
- [AC-4] `taxonomy` writes a deterministic `taxonomy.json` + `.sha256` that loads with `load_taxonomy`; only agent-filterable attributes in `attributes`.
- [AC-5] `validate_filters` returns every contract error reason with the allowed list; `find_products` / `count_products` apply `$eq`, `$in`, `$gte`, `$lte` and skip deleted products.
- [AC-6] `scripts/dev/check.sh` green; manuals updated; no changes to tests, configs, CSV, dependencies.
