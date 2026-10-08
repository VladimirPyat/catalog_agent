# System design — Catalog search agent

Status: DRAFT (Architect v3, 2026-10-07). Living document: @Planner refines a module's section in the stage that builds it (changelog line per change).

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
- Open points: JSON shape; how much of it goes into the prompt.

### executor (S1)
- Purpose: run validated queries; compute status; relax filters for the nearest match.
- Input: category, filters `{key: {op: value}}` (ops `$eq`, `$in`, `$gte`, `$lte`), limit.
- Output: {count, status: ok | too_many | empty, options (values with counts for a refiner), products [{id, name, brand, price, availability, key attributes}], relaxed (what was loosened)}.
- Depends on: db, taxonomy.
- Success check: tests per operator and status on the real S0 DB; relaxation order respected.
- Open points: tool list and signatures; thresholds; name/brand token match.

### llm (S2)
- Purpose: one client interface over OpenAI-compatible providers; provider/model chosen in `config/llm/`.
- Input: messages, tool schemas, task config (provider, model, temperature, retries); key from env.
- Output: assistant message with tool calls; usage (tokens, latency).
- Depends on: openai, httpx.
- Success check: live smoke call per configured provider returns a valid tool call.
- Open points: default model per provider (verify live); retry policy; local llama-cpp later.

### agent (S2)
- Purpose: tool loop (≤ 6 steps) with dialog state kept in code; the model proposes state operations, code validates and executes.
- Input: user text + session state {category, filters, tags, turn history}.
- Output: reply {status: results | clarify | compromise | out_of_scope, message, options [{label, value, count}], products [from executor]}; one JSONL trace line per turn (prompt version, tool calls, results, state, tokens, latency).
- Depends on: llm, taxonomy, executor.
- Success check: live tests on 15–20 simple queries; product ids always ⊂ DB; every tool call has a result.
- Open points: state operations; prompt + few-shot; when to clarify vs search.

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
