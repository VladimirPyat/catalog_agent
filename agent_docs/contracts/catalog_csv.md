# Contract: catalog_csv

Status: REFINED in stage S0 (Planner, 2026-10-08)
Changelog:
- Architect v3: draft.
- S0 (2026-10-08): final common columns, availability codes, attribute columns appended per category, warranty dropped; intermediate common-only file moved to `data/tmp/`.

- Purpose: stable hand-off from a price list to the DB import; attribute extraction can be re-run without the price list.
- Producer: `dev/catalog_build` (`prep` + `extract`). Consumer: DB import (S0-B), humans for review.
- Input: price-list file + layout profile `config/price_lists/<profile>.yaml` + category configs `config/categories/<slug>.yaml` (+ optional `<slug>.fill.yaml`).
- Output: `data/catalog_ready/<slug>.csv`, one file per category; UTF-8, comma separator, header row, rows sorted by `source_id`, `\n` line ends.

## Common columns (all categories, in this order)

| Column | Type | Example | Rule |
|---|---|---|---|
| `source` | str | `1sm` | profile id |
| `source_id` | str (6 digits, keep leading zeros) | `068336` | from `<NNNNNN>` |
| `price_list_date` | ISO date | `2026-10-06` | from the profile's date row |
| `category` | slug | `cpu` | section → category map |
| `section_path` | str | `Комплектующие/Процессоры/Процессоры Intel` | header chain, `/`-joined, trimmed |
| `name_raw` | str | cell A as is (newlines → space) | |
| `name` | str | `Процессор LGA 1151 Intel Pentium G4400 (3.3/3Mb/54W/HD510/2C2T) OEM` | without `<id>` and the last `[...]`; spaces collapsed; leading-dot artefacts (`.8Gb`, `. 500Gb`) fixed |
| `model_code` | str | `CM8066201927306 S R2DC` | text inside the last `[...]`; empty if none |
| `price` | int, rubles | `2490` | column B only |
| `availability` | enum | `in_stock` | `+` → `in_stock`; `-` → `out_of_stock`; `Под заказ …`, `Транзит` → `on_order`; unknown raw → error |

## Attribute columns (per category)

- One column per attribute key from `config/categories/<slug>.yaml`, in config order, after the common block.
- Numeric attributes: column name `<key>_<unit>` (`capacity_gb`, `base_clock_ghz`, `tdp_w`, `read_speed_mbps`, `bus_width_bit`, `frequency_mhz`); value in the canonical unit, `.` decimal separator, no unit text.
- Unitless numbers (`cores`, `modules`, `memory_slots`, `cas_latency`): column name = key.
- Bool: `true` / `false`. Enum/str: normalised spelling from the config.
- Empty cell = unknown (not parsed and not filled). No placeholder defaults, except values defined by meaning (`modules` = 1 without a kit mark).
- Value origin (`rule` / `llm`) is not a CSV column; it is listed in `data/catalog_ready/reports/extract_<slug>.csv` and carried into the DB by the import.

## Reports (ignored, `data/catalog_ready/reports/`)

- `prep_report.csv`: every section — rows, category or `skipped` / `excluded` + reason; excluded rows by row rule.
- `extract_<slug>.csv`: `source_id, key, status (missing|filled_llm|conflict), detail`.
- `coverage.csv`: `category, key, filled, total, share`.

## Errors

- Unmapped section → `skipped` in the prep report (not an error). Product row inside a mapped section without a numeric price, or unknown availability value → the run fails with the row number.

## Success check

- Per-section row counts = price list (minus listed exclusions); re-run byte-identical; golden rows per category match exactly.
