# System design — Catalog search agent

Status: DRAFT (Architect v3, 2026-10-07). Living document: @Planner refines a module's section in the stage that builds it (changelog line per change).
Changelog: 2026-10-10 — S2 refine `llm` + `agent` (dual/single, templates, finish protocol, `config/agent.yaml`); contracts `agent_reply` / `llm_engine`.

## Data flow

```mermaid
flowchart LR
  PL["price list .xlsx"] --> PREP[catalog_prep] --> CSV["data/catalog_ready/*.csv"]
  CSV --> EXT[extract] --> DB[(db: SQLite)]
  CSV --> DB
  DB --> TAX[taxonomy] --> TJ["taxonomy.json"]
  User --> WEB[api + web] --> AG[agent]
  AG <--> LLM[llm provider]
  AG -->|"tool call JSON"| VAL[taxonomy validator]
  VAL -->|"error + allowed values"| AG
  VAL -->|valid| EXE[executor] --> DB
  EXE -->|"count, status, options, products"| AG
  AG --> TR["data/traces/*.jsonl"]
  EVAL[eval] --> AG
  EVAL --> EXE
```

Code layout: runtime modules (db, catalog = taxonomy loader/validator + executor, llm, agent, api, web, core) live in `src/<module>/` (top-level packages, `src` on the path); development-only modules (catalog_prep, extract, db import, taxonomy build → `dev/catalog_build/`; eval → `dev/eval/`) import from `src` and are not shipped. Full folder map → `paths-access.mdc`.

Offline pipeline (S0): price list → CSV → attributes → DB → taxonomy. Online (S1–S3): request → agent → validated tool calls → executor → reply. Eval (S4) drives the agent and replays gold queries through the executor.

## Modules

### catalog_prep (S0)
- Purpose: turn a price list into per-category CSV; layout and section→category map live in a profile under `config/price_lists/`.
- Input: price-list file; profile (header rows, section indentation, id pattern, columns, section map).
- Output: common block (source, source_id, price_list_date, category, section_path, name_raw, name, model_code, price, availability ∈ in_stock | out_of_stock | on_order) in `data/tmp/catalog_base/<category>.csv`; extract appends attribute columns into `data/catalog_ready/<category>.csv` (→ `contracts/catalog_csv.md`); prep report (rows per section, excluded rows with reason, unmapped sections). S0 refinement 2026-10-08: warranty dropped; filter lists in `plans/stage_0.md` §4.
- Depends on: openpyxl / xlrd.
- Success check: per-section counts match the price list; re-run gives identical files; dropped rows are listed.
- Open points: exact columns; drop rules (rows without a clear price).

### extract (S0)
- Purpose: parse attribute values from product names (and section) by per-category rules in `config/categories/<slug>.yaml`; optional LLM-assisted fill for facts missing from names.
- Input: CSV rows; category config (attribute definitions + rules).
- Output: per product — list of {key, value_str, value_num, unit, origin: rule | llm}; unparsed/coverage report.
- Depends on: catalog_prep; llm (only for the fill step).
- Success check: golden rows per category match exactly; coverage per attribute reported; values validated by type/enum.
- Open points: attribute list per category (web research of shop filters, D-019); rule format; which gaps get LLM fill (D-020).

### db (S0)
- Purpose: schema, migrations, import of CSV + attributes; idempotent re-import.
- Input: CSV + extracted attributes; `DATABASE_URL`.
- Output: tables — categories (slug, slug_alt, label), attributes (key, key_alt, label, type, unit, agent_filterable, applies_when), products (source = file name, source_id unique, name, name_raw, model_code, price Numeric(12,2), availability, section_path, price_list_date, is_deleted; brand stays an attribute), product_attributes (value_str, value_num, unit, origin); tags at S5. Import flag `--missing keep|mark-deleted`. Full definition → `contracts/db_schema.md` (APPROVED in S0 2026-10-08; important/refiner roles and value synonyms stay in category config).
- Depends on: sqlalchemy, alembic.
- Success check: `alembic upgrade head`; DB counts = CSV counts; second import changes nothing.
- Open points: built in S0-B after the contract ✅.

### taxonomy (S0, extended S5)
- Purpose: build the category graph the LLM sees, and validate tool-call filters.
- Input: DB + category config (important filters, refiners, thresholds, relax order, synonyms).
- Output: `data/taxonomy/taxonomy.json` + hash — per category: attributes with type, unit, allowed values (with counts) or numeric range; validator result {ok | error with allowed values}. Only `agent_filterable` attributes go into the agent's view and tool schemas; the rest are shown on product cards only (S0 decision 2026-10-08).
- Depends on: db.
- Success check: every listed value matches ≥ 1 product; every product is reachable by at least one filter value; unknown names/values rejected.
- Open points: how much of it goes into the prompt (S2). S1 proposal pass 2 (pending ✅): `taxonomy.json` = snapshot of runtime `get_all_filters`; `price` pseudo-filter + `ops` per attribute; validator `suggest` (rapidfuzz) — `contracts/taxonomy.md` § S1 additions.

### executor (S1) — DONE (TEST_PASS 2026-10-09; contract `tools_api` STABLE)
- Purpose: give the agent the catalog's filters and answer filter queries with counts, value options and product ids (user workflow 2026-10-09: category from prompt → `filters_by_category` → `search_with_filters` → `get_options` / clarify → `get_products`).
- Input: `get_all_filters(session)` (code); tools `filters_by_category {category}`, `search_with_filters / get_options / get_products {category, filters {key: {op: value}}}` (+ `keys` for options, `limit` for products); `price` is a filter of every category (`$gte` / `$lte`) mapped to `products.price`.
- Output: `get_all_filters` → per category filters with values/counts or range (= `taxonomy.json`, recomputed at app start / after import); `search_with_filters` → {status found | empty | invalid, applied, count, errors}; `get_options` → value counts per key in the subset; `get_products` → {status found | not_found | invalid, count, ids (internal DB ids: in stock → on order → out of stock, then price, then id), truncated}. Links/cards are built by the backend. No relaxation: zero or too many → the agent shows `applied` and asks to refine. Shapes → `contracts/tools_api.md`.
- Code: `src/catalog/{filters,executor,query,schemas,tools}.py`; `run_tool(name, args, ctx)` never raises on bad input; `tool_schemas(filters_json, category)` = OpenAI function-calling JSON, category-specific for the three query tools.
- Settings: none in S1; S2 adds config for the deliver-or-clarify threshold, `max_ids`, id order, step cap.
- Depends on: db, taxonomy (validator), rapidfuzz (value suggestions).
- Success check: per operator and status on the real S0 data vs a CSV oracle; id order; deterministic JSON.
- Open points: S2 — `new_search` / category reset, config; S5 — name search. S1 refinement 2026-10-09 (pass 3, user answers Q1–Q6; relaxation dropped). S1 done 2026-10-09: implemented as above, invalid results keep the full shape with `count: null` (amendment 1).

### llm (S2) — REFINED 2026-10-10
- Purpose: thin OpenAI-compatible client (no pydantic-ai); chat + tool calls + structured parse with own JSON repair retries.
- Input: messages, tool schemas / response format, task config from `config/llm/` (provider, model, temperature, transport retries, prompt path); API key from env.
- Output: assistant turn (content and/or tool_calls) + usage (tokens, latency).
- Depends on: openai, httpx, pydantic (validation only).
- Success check: live smoke per configured provider; offline tests for transport/JSON retry loops.
- Open points: verify default model strings live (R5); llama-cpp later. Contract → `llm_engine`.

### agent (S2) — REFINED 2026-10-10
- Purpose: orchestrate catalog dialog — pre-gate → classifier → search tool loop (`finish`); dialog state and last search memory in code (D-009); user messages from Russian templates.
- Modes (`config/agent.yaml`): `dual` (default, two LLM calls) | `single` (merged prompt experiment).
- Input: user text + session {phase, category, applied, count, ids, clarify_used, history}.
- Output: `agent_reply` statuses: `bad_input` | `abuse_suspect` | `out_of_scope` | `category_unsupported` | `multiclass_unsupported` | `clarify` (too_many|empty|rephrase) | `results` | `error`. No `compromise`. Products = executor ids only. One JSONL trace line per user turn.
- Config: `max_results=10`, `max_ids=20`, `step_cap=6`, `json_retries=2` (tunable).
- Depends on: llm, taxonomy (`category_list` / slug + slug_alt), executor (`run_tool`).
- Success check: live 15–20+ scenario queries; ids ⊂ DB; templates match manuals; dual mode primary.
- Open points: live query list; optional slug_alt enrichment; Show button deferred (S3). Contract → `agent_reply`. Human scenarios → `manuals/agent_scenarios.md`.

### api + web (S3)
- Purpose: chat endpoint and server-rendered page.
- Input: POST chat message (+ session cookie, button choice).
- Output: agent reply rendered as messages, clarify buttons, product cards, compromise block, collapsible trace.
- Depends on: agent.
- Success check: TestClient tests per reply status; manual browser check.
- Open points: session store (memory for MVP); trace detail shown.

### eval (S4)
- Purpose: dataset of real queries with gold labels; runner; metrics; self-check of the scorer.
- Input: raw queries (`agent_docs/drafts/eval_query_samples.md` + user collection), taxonomy.
- Output: dataset v1 — item {id, source, turns [user text, expected clarify?], gold tool-call JSON per turn, expected final result (category, filters, status, anchor products / min count)}; run report (per-item verdict, metrics, pass rate).
- Depends on: agent, executor, taxonomy.
- Success check: mutation check — randomly altered gold labels or predictions make the scorer fail; reproducible baseline.
- Open points: exact format, labeling workflow, split, metrics, mutation operators, repeat count.
