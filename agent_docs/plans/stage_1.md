# Stage 1 — Query tools without LLM

Status: DONE (TEST_PASS 2026-10-09, 409 tests, `check.sh` exit 0; report `agent_docs/reports/test_1.md`) · instructions `coder_1.md`, `tester_1.md` (+ amendment 1) · contracts `tools_api`, `taxonomy` STABLE · Masterplan v3.2 row S1.
Changelog:
- pass 1 (2026-10-08): `search_products` with built-in nearest, cards, text match, search settings in category YAML.
- pass 2 (2026-10-09): user workflow — `get_all_filters`, `filters_by_category`, `search_with_filters`, `get_options`, `get_products` (ids); price as a filter.
- pass 3 (2026-10-09): user answers — no relaxation, no config file in S1, internal DB ids, multi-value filters at the agent's discretion, name search → S5, new search → S2; carry-over list (§7).

## 0. Scope

Masterplan S1 exit: "tools return correct counts, products, options, statuses on the S0 DB", verified by pytest on the real DB. Offline, no LLM.

S1 is **not only JSON schemas**. S0 left `src/catalog/taxonomy.py` (loader + validator) and `src/catalog/query.py` (`find_products` / `count_products`, no price, no options, no ids order). Still to build and test: `get_all_filters` with price, the four tool functions, schema generation, dispatcher, validator additions.

Out of scope: prompt, loop, step cap, deliver-or-clarify threshold, `new_search` / category reset (S2); links and cards (backend, S3); name/token search (S5); relaxation / nearest match (dropped, §6).

## 1. Agent workflow (user) → tools

| Step | Who | Tool / code |
|---|---|---|
| 1 | model picks the category from the prompt list | none; prompt list from `get_all_filters` → `category_list` |
| 2 | model asks for the category's filters | `filters_by_category` (schema now; S2 may inject by code) |
| 3 | code builds category tool schemas | `tool_schemas(filters_json, category)` |
| 4 | model sends filters found in the request (several values allowed, e.g. `gpu_model $in ["RTX 5070", "RTX 5070 Ti"]`) | `search_with_filters` → `count`, `applied` |
| 5 | count 0 or too many → model shows the applied filters and asks to refine (or offers to show what is there); no filters found → "в категории N товаров, уточните" | `get_options` → value counts for buttons |
| 6 | deliver | `get_products` → DB ids (in stock first, then price) or `not_found` |

Step cap: tool calls per turn; step 1 is not a call; a clarify reply ends the turn → the full path is two turns of 3 + 2 calls. Cap value → S2 config, start at 6 (§7).

## 2. Data facts (real DB)

- Availability: `on_order` 724, `in_stock` 269, `out_of_stock` 6 → order in stock first, never hide `on_order`.
- Price is a product column → pseudo-filter `price` (`$gte` / `$lte`, range only) in every category.
- `gpu_model` has "RTX 5070" and "RTX 5070 Ti" → validator `suggest` (rapidfuzz, installed) on mistyped values; the model may pick several via `$in`.
- Real-query check (`eval_query_samples.md`): motherboard AM4 + DDR4 + price ≤ 13 000; RTX 5070 models; DDR4 3200 16 GB; GT 1030 — all expressible.

## 3. What remains to implement (Phase B, @Coder)

| Piece | Path | What |
|---|---|---|
| Filters | `src/catalog/filters.py` (new) | `get_all_filters(session)` from the DB (logic moved from `dev/catalog_build/taxonomy_build.py`) + `price` pseudo-filter + `ops`; `category_list(...)`; recomputed at app start / after a catalog import (caller decides; no cache in S1) |
| Validator | `src/catalog/taxonomy.py` | `ops` field; `price` accepts `$gte` / `$lte` ≥ 0 only; `FilterError.suggest` (rapidfuzz) |
| Query | `src/catalog/query.py` | price bounds on `products.price`; value counts per key in a subset; ids ordered by availability rank → price → id |
| Executor | `src/catalog/executor.py` (new) | `filters_by_category`, `search_with_filters`, `get_options`, `get_products` (contract `tools_api`) |
| Tool layer | `src/catalog/schemas.py`, `src/catalog/tools.py` (new) | arg/result pydantic models; `tool_schemas`, `run_tool` (never raises on bad input) |
| Snapshot | `dev/catalog_build/taxonomy_build.py` | writes `taxonomy.json` from `get_all_filters` (same header + hash) |
| Docs | `manuals/architecture.md` | `src/catalog` modules and the tool flow |

No new folders, dependencies, or config files.

## 4. What tests must prove (Phase B, @Tester, offline, real CSV → tmp DB)

- `get_all_filters` = `taxonomy.json` snapshot; every value count = DB count; price range = DB min/max; `ops` per type.
- Each op incl. `price` bounds and `$in` with several values: `count` and `ids` equal an independent CSV oracle.
- Statuses: `found`, `empty`, `invalid` (unknown category/key/value/op, bad JSON, bad arg) with `allowed` + `suggest` ("5070" → RTX 5070 / RTX 5070 Ti).
- `get_options` counts = oracle; omitted single-value keys; price → range only.
- `get_products`: order in stock → on order → out of stock, then price, then id; `limit` + `truncated`; `not_found`; ids ⊂ DB.
- `tool_schemas`: valid JSON Schema per category; accepts real args, rejects foreign keys/ops; `run_tool` never raises on bad input; same call twice → identical JSON.
- Updated S0 tests (TAX-*, VAL-*) for `price` / `ops`; real-query scenarios from §2.

## 5. Done when

Four tools + `get_all_filters` work through `run_tool` on S0 data with correct counts, options, ids and statuses; `taxonomy.json` rebuilt from `get_all_filters`; `scripts/dev/check.sh` green; `tools_api` → STABLE after `TEST_PASS`.

## 6. Decisions (user, 2026-10-09)

- Q1 `get_all_filters` from the DB, recomputed at start / on catalog change; `taxonomy.json` = snapshot.
- Q2 step cap → S2 config, start 6, maybe 4 later.
- Q3 no config file in S1; thresholds/order → S2 carry-over.
- Q4 no relaxation: zero or too many results → agent shows the applied filters and asks to refine. Masterplan S1 wording "nearest-match relaxation" is obsolete → note for @Architect (§7).
- Q5 `get_products` returns internal DB ids.
- Q6 name search → S5. Category reset / `new_search` → S2.
- Multi-value filters (`$in`) at the agent's discretion.

## 7. Carry-over

- S2: config for the step cap (start 6), deliver-or-clarify threshold (`max_results`, proposed 10), `max_ids` (proposed 20), id order (in stock first); clarify reply shows applied filters for both 0 and too many; "new search" / category reset (maybe tool `new_search`); whether `filters_by_category` is a call or injected by code; refresh of `get_all_filters` after import.
- S2 also: `run_tool` results are strict JSON and `invalid` keeps the full shape with `count: null` — the agent may rely on it; `tool_schemas` `limit` has no `maximum` (code caps at 2**63 − 1 → `bad_arg`), add one if S2 config sets `max_ids`.
- S5: name/token search (`B650-A WIFI`, `Fury Beast`).
- @Architect: masterplan S1 row ("each status, nearest-match relaxation") and module `executor` ("nearest match") no longer match the approved design — relaxation dropped (user 2026-10-09).
