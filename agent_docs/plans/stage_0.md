# Stage 0 — Catalog data

Status: S0-A DONE (2026-10-08) · S0-B APPROVED (§10, user ✅ Q16–Q18) → `instructions/coder_0.md`, `instructions/tester_0.md` · Masterplan v3.2 row S0.
Changelog:
- pass 1 (2026-10-07): price-list analysis, candidate filters, availability map, CSV columns, work breakdown.
- pass 2 (2026-10-08): user answers Q1–Q10; filter lists narrowed; SAS/U.3 dropped; warranty dropped; LLM gap fill; `catalog_csv` refined.
- pass 3 (2026-10-08): user ✅ filter tables; `agent_filterable` flag; server-class drives + ECC Reg dropped (999 rows); LLM fill by the agent in chat; S0-A implementation spec (§8); `db_schema` contract drafted.
- pass 4 (2026-10-08): `db_schema` ✅ with edits — no `sort_order`; `source` = file name; price decimal(12,2) (`2490.00` in CSV); aliases `slug_alt`/`key_alt` authored in category YAML; `is_deleted` + import flag `--missing keep|mark-deleted`.
- pass 5 (2026-10-08): S0-A done; user accepts LLM-estimated fill values for MVP without expert review; S0-B plan (§10) with coder + tester instructions; `taxonomy` contract refined; `db_schema` origin source = fill files.

Scratch analysis output (ignored, re-creatable): `data/tmp/s0_headers.txt`, `data/tmp/s0_names_<category>.txt`.

## 0. Stage split and who does what

- **S0-A (now):** layout profile → per-category CSV with filter columns → coverage report → LLM gap fill → golden-rows tests; `db_schema` contract approved.
- **S0-B (next, same stage):** ORM + alembic + import + `taxonomy.json` + reachability tests (masterplan S0 exit criterion). No masterplan change.
- The main agent writes `dev/catalog_build/`, configs and tests directly from §8 (user ✅ Q2); no `instructions/coder_0.md` / `tester_0.md` for S0-A.

## 1. Price-list facts (`docs/1sm_price.xlsx`, 06.10.2026)

- One sheet `Sheet1`, 5095 rows × 10 columns; `openpyxl` (in `uv.lock`).
- Row 7 = `Прайс-лист от 06.10.2026` (→ `price_list_date`). Rows 10–11: column header. Data from row 12.
- Columns: A name, B price rub (kept), C–G discount prices (dropped), H warranty (dropped), I availability, J empty.
- Section header = A filled, B empty; nesting = leading spaces in A, 2 per level. Product row = A starts with `<NNNNNN>`, B numeric.
- Name pattern: `<id> <type> <specs…> <brand> <model…> (specs) [vendor code(s)]`; the last `[...]` = vendor code, may hold `A | B`.
- Availability raw: `+` 2243, `Под заказ \n7-14 дней` 2368, `Под заказ \n3-5 дней` 126, `Транзит` 53, `-` 14.

## 2. Target categories (999 rows)

| Slug | Label | Section path(s) (under `Комплектующие`) | Rows |
|---|---|---|---|
| `gpu` | Видеокарты | `Видеокарты` | 105 |
| `cpu` | Процессоры | `Процессоры/Процессоры AMD` (35), `Процессоры/Процессоры Intel` (27) | 62 |
| `motherboard` | Материнские платы | `Материнские платы/Материнские платы для AMD` (88), `…/Материнские платы для Intel` (114) | 202 |
| `ram` | Оперативная память | `Память оперативная/` `DDR3` (17), `DDR4` (78), `DDR5` (129 − 1), `SODIMM DDR3` (6), `SODIMM DDR4` (36), `SODIMM DDR5` (18) | 283 |
| `storage` | Накопители | `Жесткие диски, накопители SSD, контейнеры/` `Жесткие диски 2.5" SATA` (9), `Жесткие диски 3.5" SATA` (67 − 14), `Накопители SSD 2.5"` (126 − 7), `Накопители SSD M.2` (157 − 1), `Накопители SSD mSATA` (9) | 347 |

Not mapped (skipped): every other section, incl. `Жесткие диски SAS 2.5" | 3.5"`, `Накопители SSD PCI-E`, `Внешние боксы…`, `Док-станции…`, `Мобильное шасси`.

Excluded inside mapped sections (server class, user ✅ Q3/Q11), by name regex in the profile, reason `server`:
`Exos|WD Gold|Server Gold|Ultrastar|Enterprise Capacity|Synology HAT|DC600M|PM893|PM9A3|SSD SAS|ECC Reg` →
HDD 14 (`112939 119506 099841 121047 121266 098132 122455 122457 086405 114049 114050 101391 092516 111092`), SSD 7 (`117467 096406 109175 109176 109177 117466 115876`), RAM 1 (`117652`). The prep report lists each one.

## 3. Data quirks the extractor must handle

- Leading dot/space before numbers: `.8Gb`, `. 500Gb`, `.1Tb` → strip in `name` and before matching.
- `Мбайт/сек`, `rpm`, `MHz`; Cyrillic `Т` in `Тb` (tolerate).
- RAM capacity: DDR3 in `Mb` (`4096Mb` → 4 GB), DDR4/5 in `Gb`; capacity is per kit (`16Gb (Kit of 2)` = 2 × 8). Spellings `kit of`, `Kit of`, `Kit oif`.
- Slots `4*DDR5`, `4xDDR5`, or bare `DDR4` (1 row → fill).
- CPU spec block `(3.3/3Mb/54W/HD510/2C2T)`: GHz / cache MB / TDP W / iGPU (optional) / cores C threads T. Missing for 9 Core Ultra rows. Source errors `i5-14600KF 20C14T` (→ 14C20T), `9800X3D 8C12T` (→ 8C16T) → fill with `override: true`.
- GPU chip in parentheses: `(GT 730)`/`(GT730)`, `(RTX5060Ti)`, `(GTX1660Super)`, `(GF210)` → `GT 210`, `(R5230)` → `R5 230`, `(R7350)` → `R7 350`, `(RX580)` → `RX 580`.
- Motherboard source errors (`(H470)` on H510M, `PPRO`, wrong code at `<121387>`) stay as is.
- Speeds `560 Мбайт/сек, 510 Мбайт/сек` (1 row, `103401`); no speeds at `123233` → fill.

## 4. Approved filters (user ✅ 2026-10-08)

Conventions: storage capacity GB (1 TB = 1000 GB), RAM GB (1024 Mb = 1 GB); CPU GHz; RAM MHz; W; MB/s; rpm; bit. **Agent** = `agent_filterable`: `yes` → the attribute goes into the agent's taxonomy view and tool schemas; `no` → extracted, stored in CSV/DB, shown on product cards, but the agent does not build filters on it (revisit after S4). **Gap** = `llm` (agent fills in chat, §6), `n/a` (left empty), `—` (none).

### cpu (62)

| Key | Type | Unit | Example raw → value | Cov. | Gap | Agent |
|---|---|---|---|---|---|---|
| brand | enum | | `Intel` | 62/62 | — | yes |
| socket | enum | | `LGA 1151` → `LGA1151`; `Socket-AM4` → `AM4` | 62/62 | — | yes |
| series | enum | | `i5-12400F` → `Core i5`; `Ryzen 7 7700X` → `Ryzen 7`; `Core Ultra 5 225` → `Core Ultra 5` | 62/62 | — | yes |
| model | str | | `Core i5-12400F`, `Ryzen 5 7600`, `Pentium G4400` | 62/62 | — | yes |
| base_clock | num | GHz | `(3.3/…` → 3.3 | 53/62 | llm | yes |
| cores | num | | `6C12T` → 6 | 53/62 | llm | yes |
| threads | num | | `6C12T` → 12 | 53/62 | llm | yes |
| cache | num | MB | `/32Mb/` → 32 | 53/62 | llm | no |
| tdp | num | W | `/65W/` → 65 | 53/62 | llm | no |
| integrated_graphics | bool | | iGPU token in spec block / `Radeon` → true; Intel `F`/`KF` → false; Core Ultra without `F` → true | 62/62 | — | yes |

### gpu (105)

| Key | Type | Unit | Example | Cov. | Gap | Agent |
|---|---|---|---|---|---|---|
| brand | enum | | `PALIT` → `Palit`, `Asus` → `ASUS` | 105/105 | — | yes |
| gpu_vendor | enum | | from `gpu_model`: `GT/GTX/RTX` → `NVIDIA`, `R5/R7/RX` → `AMD` | 105/105 | — | yes |
| gpu_model | enum | | `(RTX5060Ti)` → `RTX 5060 Ti` | 105/105 | — | yes |
| vram | num | GB | `.8Gb` → 8 | 105/105 | — | yes |
| memory_type | enum | | `GDDR7`; `DDR3` | 105/105 | — | yes |
| bus_width | num | bit | `128bit`/`128-bit` → 128 | 61/105 | llm (most likely for chip + VRAM) | no |

### motherboard (202)

| Key | Type | Unit | Example | Cov. | Gap | Agent |
|---|---|---|---|---|---|---|
| brand | enum | | `Asus` → `ASUS` | 202/202 | — | yes |
| platform | enum | | section `…для AMD` → `AMD` | 202/202 | — | yes |
| socket | enum | | `Socket AM4` → `AM4`; `Socket-1700` → `LGA1700` | 202/202 | — | yes |
| chipset | enum | | `(B850)` → `B850`; `(iG41)` → `G41` | 202/202 | — | yes |
| form_factor | enum | | `ATX`, `mATX`, `mini-ITX` | 202/202 | — | yes |
| memory_type | enum | | `4*DDR5` → `DDR5` | 202/202 | — | yes |
| memory_slots | num | | `4xDDR5` → 4 | 201/202 | llm | yes |
| wifi | bool | | `WIFI…`, `WF\d`, `\bAX\b`, `WF6E` in name → true, else false | 202/202 | — | no |

### ram (283)

| Key | Type | Unit | Example | Cov. | Gap | Agent |
|---|---|---|---|---|---|---|
| brand | enum | | `G.SKILL` → `G.Skill` | 283/283 | — | yes |
| memory_type | enum | | `DDR5` | 283/283 | — | yes |
| form_factor | enum | | section `SODIMM…` → `SODIMM`, else `DIMM` | 283/283 | — | yes |
| capacity | num | GB | `16384Mb` → 16; `.8Gb` → 8 | 283/283 | — | yes |
| modules | num | | `(Kit of 2)` → 2; no mark → 1 | 283/283 | — | yes |
| frequency | num | MHz | `5600MHz` → 5600 | 283/283 | — | yes |
| cas_latency | num | | `CL40`/`C16` → 40/16 | ~60/283 | n/a | no |

### storage (347)

| Key | Type | Unit | Applies to | Example | Cov. | Gap | Agent |
|---|---|---|---|---|---|---|---|
| storage_type | enum | | all | section → `HDD`/`SSD` | 347/347 | — | yes |
| brand | enum | | all | `WD`, `Seagate`, `Samsung` | 347/347 | — | yes |
| capacity | num | GB | all | `1Tb` → 1000; `.500Gb` → 500 | 347/347 | — | yes |
| form_factor | enum | | all | section → `2.5"`, `3.5"`, `M.2`, `mSATA` | 347/347 | — | yes |
| interface | enum | | all | `SATA-3` → `SATA`; `PCI-E 4.0 x4` → `PCIe 4.0` | 347/347 | — | yes |
| rpm | num | rpm | HDD | `7200rpm` → 7200 | 61/62 | llm | yes |
| read_speed | num | MB/s | SSD | `7450/6900 Мбайт/сек` → 7450 | 283/285 | llm | no |
| write_speed | num | MB/s | SSD | → 6900 | 283/285 | llm | no |

## 5. Availability

`+` → `in_stock`; `-` → `out_of_stock`; `Под заказ …` (any), `Транзит` → `on_order`. Unknown raw → prep fails with the row number.

## 6. LLM gap fill (user ✅ Q8, Q12 variant a)

- The main agent writes `config/categories/<slug>.fill.yaml` from its own knowledge after the first `extract` run, using `reports/extract_<slug>.csv` (`status: missing`) as the to-do list; the user skims the files.
- Expected volume: cpu 9 rows × 5 values + 2 overrides; gpu 44 `bus_width`; motherboard 1 `memory_slots`; storage 1 `rpm`, 2 × (read, write). `cas_latency` is not filled.
- Entry shape → §8.4. `origin` = `llm` for every fill entry.

## 7. CSV

Contract → `agent_docs/contracts/catalog_csv.md` (REFINED in S0). One file per category `data/catalog_ready/<slug>.csv`; common block + attribute columns (numeric → `<key>_<unit>`). Intermediate common-only file `data/tmp/catalog_base/<slug>.csv`.

## 8. S0-A implementation spec (for the main agent)

Order of work: 8.1 → 8.2 → 8.3 → run `prep` → 8.4 configs → run `extract` → fill → re-run → 8.6 tests → 8.7 checks.

### 8.1 Project plumbing

- `pyproject.toml` (not deps, not lock): `[tool.pytest.ini_options] pythonpath = ["src", "."]`, `markers = ["live: real LLM API"]`, `addopts = "-m 'not live'"`; `[tool.ruff] cache-dir = ".cache/ruff"`, `src = ["src", "dev", "tests"]`; `[tool.mypy] cache_dir = ".cache/mypy"`.
- Wrappers (source `env.sh`, `PYTHONPATH=src:.`; no DB writes, downloads, deletes): `scripts/dev/test.sh`, `lint.sh`, `typecheck.sh`, `check.sh` (lint + typecheck + bandit + tests). `test_live.sh`, `run.sh` later (S2/S3).
- Packages: `dev/__init__.py`, `dev/catalog_build/__init__.py`. Nothing in `src/` is needed for S0-A.

### 8.2 Files in `dev/catalog_build/`

| File | Responsibility |
|---|---|
| `__main__.py` | argparse CLI (8.5) |
| `schemas.py` | pydantic models for the layout profile, category config, fill entries (validate on load; unknown keys → error) |
| `xlsx_reader.py` | iterate rows → `SectionRow(level, title)` / `ProductRow(row_no, name_raw, price, availability_raw)`; read the date row |
| `prep.py` | walk sections, build `section_path`, map to category, apply exclusions, clean `name`, split `model_code`, map availability, write base CSV + `prep_report.csv` |
| `text.py` | shared text helpers: whitespace collapse, leading-dot fix, last-bracket split, number parse (`,`/`.`) |
| `extract.py` | generic rule engine (8.4): per attribute run rules in order, first hit wins; normalise; convert units; apply defaults/derivations/applicability; apply fill; write final CSV + `extract_<slug>.csv` + `coverage.csv` |
| `transforms.py` | small registry of named value transforms used by configs (8.4); the only place for non-regex logic |

Price: read column B as `Decimal(str(value))`, quantize to `0.01`, write `2490.00`. `source` = basename of the profile's `file`. `name_raw` = cell A with newlines → space, nothing else changed.

Outputs: CSV via `csv` module, `lineterminator="\n"`, UTF-8 without BOM, rows sorted by `source_id`, floats printed without trailing `.0` for integers (`7200`, `3.3`). Runs are deterministic (byte-identical re-run).

### 8.3 Layout profile `config/price_lists/1sm.yaml`

```yaml
profile: 1sm                            # profile id (CLI --profile); CSV `source` = basename of `file`
file: docs/1sm_price.xlsx
sheet: Sheet1
date_row: 7
date_pattern: 'от (\d{2}\.\d{2}\.\d{4})'
data_start_row: 12
columns: {name: A, price: B, availability: I}
section: {indent_per_level: 2}          # header = name filled, price empty
product_pattern: '^<(\d{6})>\s*'
availability:
  in_stock: ['+']
  out_of_stock: ['-']
  on_order_prefixes: ['Под заказ', 'Транзит']
sections:                               # full section_path → category slug
  'Комплектующие/Видеокарты': gpu
  'Комплектующие/Процессоры/Процессоры AMD': cpu
  # … all 18 paths from §2
exclude:
  - {pattern: 'Exos|WD Gold|Server Gold|Ultrastar|Enterprise Capacity|Synology HAT|DC600M|PM893|PM9A3|SSD SAS|ECC Reg', reason: server}
```

### 8.4 Category config `config/categories/<slug>.yaml` and fill file

```yaml
slug: storage
slug_alt: [накопитель, диск, жёсткий диск, винчестер, HDD, SSD, ссд]   # aliases → categories.slug_alt
label: Накопители
attributes:
  - key: storage_type
    key_alt: [тип накопителя, тип диска]                            # aliases → attributes.key_alt
    label: Тип накопителя
    type: enum                # enum | num | str | bool
    agent_filterable: true
    rules:
      - {source: section, pattern: 'Жесткие диски', value: HDD}
      - {source: section, pattern: 'SSD', value: SSD}
  - key: capacity
    label: Объём
    type: num
    unit: GB
    agent_filterable: true
    rules:                    # source: name (default) | section; group: 1 (default); scale: multiplier
      - {pattern: '(\d+(?:[.,]\d+)?)\s*[TТ]b', scale: 1000}
      - {pattern: '(\d+(?:[.,]\d+)?)\s*Gb', scale: 1}
  - key: rpm
    label: Скорость вращения
    type: num
    unit: rpm
    agent_filterable: true
    applies_when: {storage_type: HDD}   # empty for other rows, not reported as missing
    rules: [{pattern: '(\d{4,5})\s*rpm'}]
  - key: brand
    label: Производитель
    type: enum
    agent_filterable: true
    rules: [{pattern: '(?:Gb|Tb|Тb)\s+(\S+(?:\s+Power)?)'}]
    normalize:                # canonical: [aliases], case-insensitive exact match on the captured text
      WD: [WD, 'Western Digital']
      Silicon Power: [Silicon Power, Silicon]
      HIKSEMI: [HIKSEMI, HIKVision]
```

`slug_alt` / `key_alt` are required lists (may be empty); the main agent fills 3–6 common Russian/English aliases per category and per `agent_filterable` attribute. They are not used by `extract`; the S0-B import copies them into the DB.

Rule semantics: rules run in order on the cleaned `name` (or the section title); first match wins. Optional per rule: `value` (fixed result when matched), `scale`, `transform` (name from `transforms.py`, e.g. `split_alnum`: `RTX5060Ti` → `RTX 5060 Ti`; `upper`; `gpu_chip`). Attribute-level: `default` (used when no rule matched, e.g. `modules: 1`, `wifi: false`, `integrated_graphics` via rules with `value`), `derive: {from: gpu_model, map: {NVIDIA: '^(GT|GTX|RTX)', AMD: '^(R\d|RX)'}}`, `applies_when`, `normalize`, `allowed` (optional closed list; value outside → `conflict` in the report). Numeric attributes: number → float × `scale`; RAM `Mb` rule uses `scale: 0.0009765625`.

Fill file `config/categories/<slug>.fill.yaml`:

```yaml
- {source_id: '116273', key: base_clock, value: 3.3, note: 'Core Ultra 5 225, P-core base'}
- {source_id: '109792', key: cores, value: 14, override: true, note: 'source says 20C14T'}
```

Applied after rules: an entry fills an empty value; with `override: true` it replaces a rule value. Origin `llm` goes to the extract report (`filled_llm`). An entry for an unknown `source_id`/`key` → error.

### 8.5 CLI

```
uv run --locked python -m dev.catalog_build prep    [--profile 1sm] [--category SLUG] [--out-dir DIR]
uv run --locked python -m dev.catalog_build extract [--category SLUG] [--out-dir DIR]
uv run --locked python -m dev.catalog_build build   [--category SLUG] [--out-dir DIR]   # prep + extract
```

Defaults: base CSV → `data/tmp/catalog_base/`, final CSV → `data/catalog_ready/`, reports → `data/catalog_ready/reports/`. `--out-dir` redirects all three (tests use `tmp_path`). Exit code ≠ 0 on contract errors (unknown availability, product row without price, config validation, fill entry for a missing row). Prints a one-line summary per category (rows, excluded, coverage of `agent_filterable` attributes).

### 8.6 Tests (offline, real price list)

- `tests/integration/test_catalog_build.py`, fixture runs `build` once into `tmp_path` (module scope).
- Golden rows `tests/fixtures/golden/<slug>.yaml` — `{source_id: {column: expected}}`, comparing listed columns exactly; for fill-based values assert non-empty only. Proposed rows:

| Slug | source_id | Expected (key columns) |
|---|---|---|
| cpu | 068336 | Intel, LGA1151, Pentium, `Pentium G4400`, 3.3 GHz, 2C/2T, cache 3, tdp 54, iGPU true, price `2490.00`, source `1sm_price.xlsx`, in_stock, name `Процессор LGA 1151 Intel Pentium G4400 (3.3/3Mb/54W/HD510/2C2T) OEM`, model_code `CM8066201927306 S R2DC` |
| cpu | 104553 | Intel, LGA1700, Core i5, `Core i5-13400F`, 2.5, 10C/16T, iGPU false |
| cpu | 113009 | AMD, AM5, Ryzen 5, `Ryzen 5 7500F`, 3.7, 6C/12T, iGPU false |
| cpu | 116273 | Intel, LGA1851, Core Ultra 5, `Core Ultra 5 225`, iGPU true; base_clock/cores/threads non-empty |
| gpu | 117290 | MSI, NVIDIA, `RTX 5060 Ti`, 8 GB, GDDR7; bus_width non-empty; on_order |
| gpu | 122707 | AFOX, NVIDIA, `GT 210`, 1 GB, GDDR2 |
| gpu | 116243 | ASUS, AMD, `RX 9070`, 16 GB, GDDR6 |
| motherboard | 097040 | ASRock, AMD, AM4, B550, mATX, DDR4, 4 slots, wifi false |
| motherboard | 116856 | ASUS, AMD, AM5, B850, mini-ITX, DDR5, 2 slots, wifi true |
| motherboard | 112313 | ASUS, Intel, LGA1700, H610, mATX, DDR5, 2 slots (`2xDDR5`) |
| ram | 101359 | Patriot, DDR3, DIMM, 16 GB, 2 modules, 1600 MHz |
| ram | 104924 | Kingston, DDR5, DIMM, 32 GB, 1 module, 5200 MHz, CL 40 |
| ram | 102184 | Digma, DDR3, SODIMM, 4 GB, 1 module, 1600 MHz, CL empty |
| storage | 092415 | HDD, WD, 500 GB, 2.5", SATA, 7200 rpm, read/write empty |
| storage | 104260 | SSD, Samsung, 1000 GB, M.2, PCIe 4.0, read 7450, write 6900, rpm empty |
| storage | 102673 | SSD, Netac, 1000 GB, mSATA, SATA |

- Other tests: row counts per category = §2; excluded ids absent from CSV and present in `prep_report.csv`; `availability ⊂ {in_stock, out_of_stock, on_order}`; re-run byte-identical; every `agent_filterable` attribute 100 % filled where it applies (after fill); every config loads and every `.fill.yaml` entry hits an existing row.

### 8.7 Done when (S0-A)

`scripts/dev/check.sh` green; five CSV files in `data/catalog_ready/`; `coverage.csv` shows 100 % for every `agent_filterable` attribute; user skimmed the fill files; `db_schema` ✅. Then `manuals/architecture.md` tree gets `dev/catalog_build/`, `config/price_lists/`, `config/categories/` (per `documentation.mdc`), and a short run section in `manuals/` for the catalog build.

## 9. Decisions (user, 2026-10-08)

- Q1 S0-A / S0-B split inside S0. Q2 main agent writes the code; golden-rows tests kept.
- Q3/Q11 RAM incl. SODIMM kept; SAS, U.3 and server-class SATA drives and ECC Reg RAM dropped.
- Q4 + pass 3: filter tables approved; secondary attributes (`cache`, `tdp`, `bus_width`, `wifi`, `cas_latency`, `read_speed`, `write_speed`) are stored but `agent_filterable: false` until after S4.
- Q14 brand = regular attribute. Q15 soft delete `is_deleted`; S0-B import flag `--missing keep|mark-deleted` (default keep, no hard delete).
- DB review: no `sort_order`; `source` = file name; price decimal(12,2); aliases `slug_alt` / `key_alt` in category YAML → DB.
- Pass 5: LLM-estimated fill values are accepted for MVP without expert review (the catalog is based on a real price list; no obvious fakes).
- Q5 `Транзит` = `on_order`; no lead time; English codes. Q6 one CSV per category. Q7 rules in `config/categories/<slug>.yaml`. Q8/Q12 LLM fill written by the agent in chat. Q9 no warranty. Q10 `.gitignore` needs no change. Q13 `integrated_graphics` kept and agent-filterable.

## 10. S0-B — DB, import, taxonomy (APPROVED, pass 5)

User ✅ 2026-10-08: Q16 minimal `find_products` / `count_products` now, tools with statuses/options/relax in S1; Q17 and Q18 as proposed below.

Executed by @Coder (`instructions/coder_0.md`) then @Tester (`instructions/tester_0.md`) — user request 2026-10-08. Contracts: `db_schema` (APPROVED), `taxonomy` (REFINED, waiting ✅). Inputs: `data/catalog_ready/*.csv` (S0-A output, tracked), `config/categories/*.yaml`, `*.fill.yaml`. No new dependencies (sqlalchemy, alembic, pydantic-settings installed). No new top-level folders: `src/{core,db,catalog}/` and `alembic/` are in `Project folders`; `alembic.ini` sits in the project root (standard place; the `tooling.mdc` command `alembic upgrade head` runs from the root).

### 10.1 Components

| Piece | Path | What |
|---|---|---|
| settings | `src/core/settings.py` | pydantic-settings `Settings.database_url` (env `DATABASE_URL`, default `sqlite:///data/db/catalog.db`); a relative SQLite path resolves against the project root, parent dir created on engine creation |
| ORM | `src/db/orm.py` | 4 tables exactly per `db_schema` (types, nullability, check constraints, unique keys, indexes) |
| session | `src/db/session.py` | `make_engine(url)` (SQLite → `PRAGMA foreign_keys=ON` on connect), `make_session_factory(engine)` |
| migrations | `alembic.ini`, `alembic/env.py`, `alembic/versions/0001_initial.py` | URL: `-x db_url=…` → `config.attributes["db_url"]` (tests) → settings; `render_as_batch=True`; `target_metadata = Base.metadata`; migration matches the ORM (autogenerate diff after upgrade is empty) |
| import | `dev/catalog_build/importer.py` + CLI `import` | per `db_schema` § Import: upsert categories/attributes from config, products by `source_id`, replace values; `--missing keep\|mark-deleted`; origin from fill files; idempotent; summary per category (inserted, updated, unchanged, restored, missing kept/marked, values) |
| taxonomy build | `dev/catalog_build/taxonomy_build.py` + CLI `taxonomy` | DB + config → `data/taxonomy/taxonomy.json` + `.sha256` per `taxonomy` contract; `--db-url`, `--out-dir` |
| taxonomy runtime | `src/catalog/taxonomy.py` | pydantic models of the JSON, `load_taxonomy(path)`, `validate_filters(tax, category, filters)` per contract |
| filter query (Q16) | `src/catalog/query.py` | `find_products(session, category, filters, *, limit=None) -> list[Product]` and `count_products(...)` for **validated** filters: `$eq`/`$in`/`$gte`/`$lte` on EAV values, `is_deleted = false`, order by price asc then `source_id`. No statuses, options, relax — those are S1 |

`src/` never imports `dev/`. `dev/catalog_build` reuses `schemas.load_category` / `load_fill` and `AttributeCfg.column` for CSV column names.

### 10.2 Value mapping CSV → `product_attributes`

| type | CSV cell | value_str | value_num | unit |
|---|---|---|---|---|
| num | `3.3` | `3.3` (as in CSV) | 3.3 | `attributes.unit` |
| enum / str | `RTX 5060 Ti` | same | null | null |
| bool | `true` / `false` | same | 1 / 0 | null |

Empty cell → no row. Parse failure, enum outside `allowed`, bool not `true`/`false` → that category's transaction rolls back, error names `source_id` + column.

### 10.3 Commands (after S0-B)

```
uv run --locked alembic upgrade head
uv run --locked python -m dev.catalog_build import [--category SLUG] [--missing keep|mark-deleted]
uv run --locked python -m dev.catalog_build taxonomy
```

`scripts/dev/*` stay read-only for the DB; DB writes run only via the commands above. Tests never touch `data/db/catalog.db` / `data/taxonomy/` — they use `tmp_path` (`-x db_url` / `config.attributes`, `--out-dir`).

### 10.4 Tests (@Tester, offline, real CSV)

- `tests/integration/test_db_schema.py`: upgrade head on an empty tmp DB; autogenerate diff empty; downgrade base → upgrade head works; FK pragma on.
- `tests/integration/test_db_import.py`: per category DB rows = CSV rows; value rows per key = non-empty cells; price `Decimal` equal to CSV; origin `llm` count per category = matching fill entries (cpu 48, gpu 44, motherboard 1, storage 3); re-import changes nothing (`imported_at` unchanged); `mark-deleted` with one row removed from a tmp CSV copy marks exactly that row, `keep` marks none, re-adding restores it; contract errors (extra CSV column, missing column, bad availability, bad number) fail without partial writes.
- `tests/integration/test_taxonomy.py`: file deterministic (two builds byte-identical, hash file matches); only agent-filterable keys in `attributes`; every count = `count_products` with `$eq`; reachability per contract; deleted products excluded.
- `tests/unit/test_taxonomy_validator.py`: every error reason; case-insensitive enum normalisation; num `$gte`/`$lte` with any number; several ops per key.
- `tests/integration/test_catalog_search.py` — "find products like a shop user": ≥ 2 scenarios per category, expected `source_id` sets computed independently from the CSV with plain `csv` code (oracle), compared with `find_products`; plus anchor ids from golden rows (e.g. cpu `{socket: LGA1151}` contains `068336`; gpu `{gpu_model: RTX 5060 Ti, brand: MSI}` contains `117290`; storage `{storage_type: HDD, form_factor: 2.5"}` contains `092415`), a combined numeric range (`ram {memory_type: DDR5, capacity: {$gte: 32}}`), an empty result, and `applies_when` (`rpm` only on HDD).

### 10.5 Done when (S0-B = S0 exit)

`alembic upgrade head` creates `data/db/catalog.db`; `import` loads 999 products (cpu 62, gpu 105, motherboard 202, ram 283, storage 347); `taxonomy` writes `taxonomy.json` + hash; `scripts/dev/check.sh` green incl. the tests above; manuals updated (architecture: db / taxonomy / query; configuration_guide: `DATABASE_URL`; quickstart: DB build commands); `TEST_PASS` in progress.

### 10.6 Open questions (pass 5)

- Q16 "Tools" in this stage: the agent tools with statuses/options/relaxation are S1 (masterplan). Proposal: S0-B adds only `find_products` / `count_products` for validated filters so the tester can find real products by filters; S1 builds the tools on top of it.
- Q17 Taxonomy content: agent view = only `agent_filterable` attributes (others listed as `card_attributes`); numeric attributes get both `range` and the value list with counts.
- Q18 Validator strictness: enum values matched case-insensitively and returned in canonical spelling; numeric `$eq`/`$in` must hit an existing value, `$gte`/`$lte` accept any number.
