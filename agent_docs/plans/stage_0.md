# Stage 0 — Catalog data (DRAFT, pass 2)

Status: DRAFT (Planner, 2026-10-08) · Masterplan v3.2 row S0.
Changelog:
- pass 1 (2026-10-07): price-list analysis, candidate filters, availability map, CSV columns, work breakdown.
- pass 2 (2026-10-08): user answers Q1–Q10 applied (decision log §9); filter lists narrowed; SAS/U.3 drives dropped; warranty dropped; gap fill via LLM; `catalog_csv` contract refined.

Scratch analysis output (ignored, re-creatable): `data/tmp/s0_headers.txt` (all 204 sections with row counts), `data/tmp/s0_names_<category>.txt` (section, price, warranty, availability, name for every target row).

## 0. Stage split (user ✅ Q1)

- **S0-A (now):** layout profile → per-category CSV with filter columns → coverage report → LLM gap fill → `db_schema` contract approved.
- **S0-B (right after, same stage):** ORM + alembic + import + `taxonomy.json` + reachability tests (masterplan S0 exit criterion). No masterplan change.
- Implementation (user ✅ Q2): the main agent writes `dev/catalog_build/` and configs directly from this plan; no `instructions/coder_0.md` / `tester_0.md` for S0-A. One small golden-rows pytest per category is kept (`tests/integration/`).

## 1. Price-list facts (`docs/1sm_price.xlsx`, 06.10.2026)

- One sheet `Sheet1`, 5095 rows × 10 columns; read with `openpyxl` (in `uv.lock`, works under `uv run --locked`).
- Rows 1–9: shop header, row 7 = `Прайс-лист от 06.10.2026` (source of `price_list_date`). Rows 10–11: column header (two lines). Data from row 12.
- Columns: A `Наименование товаров`, B `Цена, руб.` (the only price we keep), C–G discount prices 3–7 % (dropped), H `Гарантия, мес.` (dropped, Q9), I `Наличие`, J empty.
- Section header row = name in A, B empty. Nesting = leading spaces in A, 2 per level (`'Комплектующие'` → `'  Процессоры'` → `'    Процессоры AMD'`). A header with 0 products is a group.
- Product row = A starts with `<NNNNNN>` (6-digit shop id), B numeric. All product rows match; no stray rows.
- Name pattern: `<id> <type word(s)> <key specs…> <brand> <model…> (specs) [vendor part number(s)]`. The last `[...]` is the vendor code; may hold two codes separated by `|`.
- Availability raw values (whole list): `'+'` 2243, `'Под заказ \n7-14 дней'` 2368, `'Под заказ \n3-5 дней'` 126, `'Транзит'` 53, `'-'` 14.

## 2. Target categories and price-list sections

| Slug | Label | Section path(s) | Rows |
|---|---|---|---|
| `gpu` | Видеокарты | `Комплектующие / Видеокарты` | 105 |
| `cpu` | Процессоры | `Комплектующие / Процессоры / Процессоры AMD` (35), `… / Процессоры Intel` (27) | 62 |
| `motherboard` | Материнские платы | `Комплектующие / Материнские платы / … для AMD` (88), `… для Intel` (114) | 202 |
| `ram` | Оперативная память | `Комплектующие / Память оперативная / DDR3` (17), `DDR4` (78), `DDR5` (129), `SODIMM DDR3` (6), `SODIMM DDR4` (36), `SODIMM DDR5` (18) | 284 |
| `storage` | Накопители (SSD + HDD) | `Комплектующие / Жесткие диски, накопители SSD, контейнеры /` `Жесткие диски 2.5" SATA` (9), `Жесткие диски 3.5" SATA` (67), `Накопители SSD 2.5"` (125), `Накопители SSD M.2` (157), `Накопители SSD mSATA` (9) | 367 |
| | | **Total** | **1020** |

Excluded (Q3, server drives and non-drives):
- sections `Жесткие диски SAS 2.5" | 3.5"` (9), `Накопители SSD PCI-E` (1, U.3), `Внешние боксы для накопителей` (52), `Док-станции для жестких дисков` (8), `Мобильное шасси` (6);
- row rule inside `Накопители SSD 2.5"`: name contains `SSD SAS` (1 row, `<117467>`). Excluded rows are listed in the prep report with the reason.
- Open (Q11): server-class SATA drives (Exos, WD Gold/Ultrastar, Kingston DC600M, Samsung PM893/PM9A3, ~15 rows) and 1 DDR5 ECC Reg module.

## 3. Data quirks the extractor must handle

- Leading dot/space before small numbers (sort artefact): `.8Gb`, `. 500Gb`, `.1Tb`, `.120Gb` → strip.
- `Мбайт/сек` for speeds; `rpm`; `MHz`; Cyrillic `Т` in `Тb` (only in dropped SAS rows, still tolerate).
- RAM capacity: DDR3 in `Mb` (`4096Mb`, `16384Mb`), DDR4/DDR5 in `Gb`. Capacity is per kit: `16Gb … (Kit of 2)` = 2 × 8 GB. Spellings `kit of`, `Kit of`, `Kit oif`.
- Slot counts `4*DDR5`, `4xDDR5`, or just `DDR4` (1 row).
- CPU spec block `(3.3/3Mb/54W/HD510/2C2T)` = base GHz / cache MB / TDP W / iGPU (optional) / cores C threads T. Missing for 9 Intel Core Ultra rows. Source errors: `i5-14600KF … 20C14T` (really 14C20T), `9800X3D … 8C12T` (really 8C16T) — fix via the fill file (§6), origin `llm`.
- GPU chip in parentheses with inconsistent spacing: `(GT 730)` / `(GT730)`, `(RTX5060Ti)`, `(GTX1660Super)`, `(GF210)`, `(R5230)`.
- Motherboard errors: `PRIME H510M-K (H470)`, `PPRO B850M-B`, wrong part number at `<121387>` — keep as is, note in the extract report.
- Speeds `560 Мбайт/сек, 510 Мбайт/сек` instead of `560/510` (1 row); one SSD without speeds.

## 4. Filter lists (pass 2, for user ✅)

Conventions: keys English snake_case; one canonical unit per numeric attribute; storage capacity GB (1 TB = 1000 GB), RAM capacity GB (1024 Mb = 1 GB); CPU clock GHz; RAM clock MHz; power W; speeds MB/s; spindle rpm; bus bit. Enum values normalised to one spelling (`LGA1700`, `AM5`, `RTX 5060 Ti`, `mATX`). "Cov." = rows where a first-pass regex finds the value. "Gap" = how missing values are filled: `llm` (LLM fill, §6), `n/a` (left empty on purpose), `—` (no gaps).

### cpu (62)

| Key | Label | Type | Unit | Example raw → value | Cov. | Gap |
|---|---|---|---|---|---|---|
| brand | Производитель | enum | | `Intel` | 62/62 | — |
| socket | Сокет | enum | | `LGA 1151` → `LGA1151`; `Socket-AM4` → `AM4` | 62/62 | — |
| series | Серия | enum | | `i5-12400F` → `Core i5`; `Ryzen 7 7700X` → `Ryzen 7` | 62/62 | — |
| model | Модель | str | | `Core i5-12400F`, `Ryzen 5 7600` | 62/62 | — |
| base_clock | Базовая частота | num | GHz | `(3.3/…` → 3.3 | 53/62 | llm |
| cores | Ядра | num | | `/6C12T` → 6 | 53/62 | llm |
| threads | Потоки | num | | `/6C12T` → 12 | 53/62 | llm |
| cache | Кэш | num | MB | `/32Mb/` → 32 | 53/62 | llm |
| tdp | TDP | num | W | `/65W/` → 65 | 53/62 | llm |
| integrated_graphics | Встроенная графика | bool | | `HD730`/`Vega 7`/`Radeon` → true; Intel `F`/`KF` → false | 62/62 | — |

### gpu (105)

| Key | Label | Type | Unit | Example raw → value | Cov. | Gap |
|---|---|---|---|---|---|---|
| brand | Производитель карты | enum | | `PALIT` → `Palit` | 105/105 | — |
| gpu_vendor | Производитель чипа | enum | | from chip: `RTX5060` → `NVIDIA`, `RX9070` → `AMD` | 105/105 | — |
| gpu_model | Видеочип | enum | | `(RTX5060Ti)` → `RTX 5060 Ti`; `(GF210)` → `GT 210` | 105/105 | — |
| vram | Объём видеопамяти | num | GB | `.8Gb` → 8 | 105/105 | — |
| memory_type | Тип памяти | enum | | `GDDR7` | 105/105 | — |
| bus_width | Шина памяти | num | bit | `128bit`/`128-bit` → 128 | 61/105 | llm (most likely value for the chip + VRAM) |

Dropped: video outputs, low profile, colour.

### motherboard (202)

| Key | Label | Type | Unit | Example raw → value | Cov. | Gap |
|---|---|---|---|---|---|---|
| brand | Производитель | enum | | `Asus`/`ASUS` → `ASUS` | 202/202 | — |
| platform | Платформа | enum | | section `… для AMD` → `AMD` | 202/202 | — |
| socket | Сокет | enum | | `Socket AM4` → `AM4`; `Socket-1700` → `LGA1700` | 202/202 | — |
| chipset | Чипсет | enum | | `(B850)` → `B850`; `(iG41)` → `G41` | 202/202 | — |
| form_factor | Форм-фактор | enum | | `ATX`, `mATX`, `mini-ITX` | 202/202 | — |
| memory_type | Тип памяти | enum | | `4*DDR5` → `DDR5` | 202/202 | — |
| memory_slots | Слоты памяти | num | | `4*DDR5`/`4xDDR5` → 4 | 201/202 | llm |
| wifi | Wi-Fi | bool | | `WIFI`, `WIFI6E`, `WF7`, `AX` in model → true, else false | 202/202 (derived) | — |

### ram (284)

| Key | Label | Type | Unit | Example raw → value | Cov. | Gap |
|---|---|---|---|---|---|---|
| brand | Производитель | enum | | `G.SKILL` → `G.Skill` | 284/284 | — |
| memory_type | Тип памяти | enum | | `DDR5` | 284/284 | — |
| form_factor | Форм-фактор | enum | | section `SODIMM …` → `SODIMM`, else `DIMM` | 284/284 | — |
| capacity | Объём комплекта | num | GB | `16384Mb` → 16; `.8Gb` → 8 | 284/284 | — |
| modules | Модулей в комплекте | num | | `(Kit of 2)` → 2; no mark → 1 | 284/284 | — |
| frequency | Частота | num | MHz | `5600MHz` → 5600 | 284/284 | — |
| cas_latency | Тайминг CL | num | | `CL40`/`C16` → 40/16 | 60/284 | n/a (empty; a CL filter returns only rows that state CL) |

Dropped: RGB, heatsink.

### storage (367)

| Key | Label | Type | Unit | Example raw → value | Cov. | Gap |
|---|---|---|---|---|---|---|
| storage_type | Тип | enum | | section → `HDD` / `SSD` | 367/367 | — |
| brand | Производитель | enum | | `WD`, `Seagate`, `Samsung` | 367/367 | — |
| capacity | Объём | num | GB | `1Tb` → 1000; `.500Gb` → 500; `1.92Tb` → 1920 | 367/367 | — |
| form_factor | Форм-фактор | enum | | section → `2.5"`, `3.5"`, `M.2`, `mSATA` | 367/367 | — |
| interface | Интерфейс | enum | | `SATA-3`/`SATA` → `SATA`; `PCI-E 4.0 x4` → `PCIe 4.0` | 367/367 | — |
| read_speed | Скорость чтения | num | MB/s | `7450/6900 Мбайт/сек` → 7450 (SSD only) | 289/291 | llm |
| write_speed | Скорость записи | num | MB/s | → 6900 (SSD only) | 289/291 | llm |
| rpm | Скорость вращения | num | rpm | `7200rpm` → 7200 (HDD only) | 75/76 | llm |

`read_speed`/`write_speed` apply only to SSD, `rpm` only to HDD; the other type stays empty (attribute applicability goes into the category config). Dropped: HDD buffer, NAND type, M.2 length.

Reachability: the 100 %-coverage attributes (`socket`, `gpu_model`, `vram`, `chipset`, `memory_type`, `capacity`, `storage_type`, `brand`) already reach every row; the formal check is a S0-B test.

## 5. Availability (user ✅ Q5)

| Raw | Code |
|---|---|
| `+` | `in_stock` |
| `-` | `out_of_stock` |
| `Под заказ \n7-14 дней`, `Под заказ \n3-5 дней`, `Транзит` | `on_order` |

English codes in CSV and DB; Russian labels later in the UI. No lead-time column. Unknown raw value → prep fails loudly.

## 6. LLM gap fill (user ✅ Q8, D-020)

- Scope: values marked `llm` in §4 — 9 Core Ultra spec blocks (45 values), 44 GPU bus widths, 1 slot count, 2 SSD speed pairs, 1 HDD rpm, plus the 2 known source errors in CPU specs.
- Output: `config/categories/<slug>.fill.yaml` — list of `{source_id, key, value, origin: llm, note}`; `extract` applies it after the regex rules (fill wins only where the rule found nothing, or where an entry is marked `override: true`).
- How the values are produced → Q12.

## 7. CSV (contract `catalog_csv`, refined in S0)

One file per category `data/catalog_ready/<slug>.csv` (each category has its own filter columns). Columns: common block (`source`, `source_id`, `price_list_date`, `category`, `section_path`, `name_raw`, `name`, `model_code`, `price`, `availability`) + one column per filter key; numeric columns carry the canonical unit in the header (`capacity_gb`, `base_clock_ghz`). Full definition → `agent_docs/contracts/catalog_csv.md`.

Internal intermediate: `prep` writes the common block to `data/tmp/catalog_base/<slug>.csv` (ignored); `extract` reads it and writes the final file. Users see only the final file.

## 8. Work breakdown (re-runnable, per step and per category)

Entry point: `uv run --locked python -m dev.catalog_build <step> [--category <slug>]` (with `PYTHONPATH=src`).

| # | Step | Writes | Done when |
|---|---|---|---|
| 1 | Layout profile `config/price_lists/1sm.yaml`: header rows, columns, section detection, section → category map, exclusion rules, availability map | config | profile loads; unmapped sections listed |
| 2 | `prep` | `data/tmp/catalog_base/<slug>.csv`, `data/catalog_ready/reports/prep_report.csv` (every section: rows, category or `skipped`/`excluded` + reason) | counts = §2; re-run byte-identical |
| 3 | Category configs `config/categories/<slug>.yaml`: attributes (key, label, type, unit, applicability, enum normalisation) + regex rules | config | §4 encoded |
| 4 | `extract` | `data/catalog_ready/<slug>.csv`, `reports/extract_<slug>.csv` (row, key, reason), `reports/coverage.csv` | coverage per attribute = §4 or better |
| 5 | LLM gap fill → `config/categories/<slug>.fill.yaml`; re-run step 4 | config | all `llm` gaps filled; `cas_latency` stays partial |
| 6 | Golden-rows pytest per category (`tests/integration/test_catalog_build.py`, 3–5 rows each) | tests | green offline |
| 7 | `contracts/db_schema.md` → user ✅ | contract | approved → S0-B |

## 9. Decisions (user answers 2026-10-08)

- Q1 ✅ S0-A / S0-B split inside S0.
- Q2 ✅ main agent writes the scripts; golden-rows test kept.
- Q3 RAM incl. SODIMM kept; SAS and U.3 server drives dropped.
- Q4 Core filters approved (socket, chipset, GPU chip, capacity, memory type, memory clock, storage type, interface, brand); GPU bus width and RAM timings important; bus width gaps → most likely value; CL gaps → empty (n/a); low-value attributes (RGB, outputs, LP, NAND, buffer) dropped.
- Q5 `Транзит` = `on_order`; no lead time; English codes.
- Q6 one CSV per category with its own filter columns.
- Q7 regex rules in `config/categories/<slug>.yaml`.
- Q8 gaps filled by LLM; MVP accuracy not critical.
- Q9 no warranty in CSV.
- Q10 `.gitignore` already ignores the `data/` subfolders and does not hide `masterplan.md` (pass-1 note was a misread of command output); no change needed.

## 10. Open questions

- Q11 Server-class SATA drives (~15) and the DDR5 ECC Reg module: keep or drop?
- Q12 LLM fill mechanism: (a) the agent in chat writes `*.fill.yaml` from its own knowledge, user skims it (no API, no new code; proposed); (b) a dev script calls the API via `config/llm/` (needs network + LLM config earlier than S2).
- Q13 Keep `wifi` (motherboard) and `integrated_graphics` (cpu): both derived for 100 % of rows and common in shop filters.
