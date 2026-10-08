# MASTERPLAN — Catalog search agent (PC components)

## 0. Header

- Version: v3.2 · Status: APPROVED (user ✅ 2026-10-07) · Date: 2026-10-07 · Author: @Architect
- Inputs: `docs/tz.md`, `docs/agent_draft.md`, `docs/1sm_price.xlsx` (catalog, 2026-10-06), `docs/vist-price-190118 .xls` (structure example only), `agent_docs/drafts/eval_query_samples.md` (22 raw queries).
- Detail: `agent_docs/plans/system_design.md` (modules, data flow), `agent_docs/contracts/` (boundaries). Both DRAFT; @Planner refines them per stage.

Changelog:
- v1 (2026-10-06): first draft.
- v2 (2026-10-07): catalog = `1sm_price.xlsx`, CSV contract, extraction design, eval pipeline, 9 stages.
- v2.1 (2026-10-07): deps installed, provider registry, eval aligned with real samples.
- v3 (2026-10-07): rewritten in the short format: 6 large stages (UI before eval, complex scenarios deferred to S5), modules with input/output/check, stage-level detail moved to open points; no cassettes — agent tests are live; eval keeps tool-call JSON + final result + mutation check. Layout `src/catalog_agent/` (runtime) + `dev/` (dev-only); domain rules drafted per stage.
- v3.1 (2026-10-07): user ✅ extra packages installed: python-multipart, rapidfuzz, pytest-timeout (dev). Later packages are requested by @Planner per stage.
- v3.2 (2026-10-07): flat `src/` layout without the `catalog_agent` package level (D-026); planned tree added to `manuals/architecture.md`.

## 1. Goal

A chat agent that turns a Russian free-text request ("видюха 5070 от Palit", "SSD на терабайт") into a validated catalog query and returns real products, asking for clarification when the request is underspecified and offering the nearest match when nothing fits (tz.md "Концепция").

- **MVP:** 5 categories (`gpu`, `cpu`, `motherboard`, `ram`, `storage`) from one price list; simple exact and incomplete requests; web chat; eval on real queries.
- **Later (S5 and beyond):** task/tag scenario ("для локальных LLM"), compound numeric filters, compatibility ("материнка под Ryzen 5 7600 с 4 слотами"), more categories (config only), local LLM (llama-cpp), Postgres.
- **Out:** scrapers/parsers (the user collects data himself), full PC build, cart, auth, price tiers.

## 2. Spec clarifications

| Question | Answer | Decision |
|---|---|---|
| Data source | ready price lists → per-category CSV, not DNS parsing | D-001, D-002, D-011 |
| UI | FastAPI + Jinja2 + vanilla JS instead of Streamlit | D-003 |
| Agent framework | own tool loop instead of LangChain ReAct | D-005 |
| `ask_user` | final reply with status `clarify` and buttons from the catalog | D-006 |
| EAV values | `product_attributes` also stores a numeric value and a unit | D-004 |
| DB | SQLite now; Postgres = change `DATABASE_URL` | D-004 |
| LLM provider/model | only via `config/llm/`; one default model per provider; real API, no stubs | D-013, D-015, D-023 |
| Attribute list | defined at S0 planning from common shop filters, checked on our data | D-019 |
| Facts missing from names | filled by LLM-assisted lookup if the rows are few; MVP accuracy not critical | D-020 |
| Brand / vendor | a regular filter attribute | D-021 |
| Task tags, compound filters, compatibility | deferred to S5 | D-018 |
| Whole-build / build-review requests | `out_of_scope` with a steer to per-category search | D-017 |
| Eval label | gold tool-call JSON **and** expected final result; multi-turn with clarification; mutation check | D-022 |

## 3. Stages

Every stage ends with automated tests that prove its module works on real data, not only a demo.

| Id | Goal | Modules | Exit criterion | How we verify |
|---|---|---|---|---|
| S0 | Catalog data: price list → CSV → attributes → DB → taxonomy | catalog_prep, extract, db, taxonomy | 5 categories in DB with attributes; taxonomy built; filters reach every product | pytest: row counts CSV = price-list sections = DB; golden rows per category; "every product is reachable by ≥ 1 filter value"; coverage report |
| S1 | Query tools without LLM | executor | tools return correct counts, products, options, statuses on the S0 DB | pytest on the real DB: each operator, each status, nearest-match relaxation |
| S2 | Agent on simple exact/incomplete requests | llm, agent | agent picks category + filters for simple requests, asks when underspecified, never invents products | live pytest on 15–20 simple queries; trace review; product ids ⊂ DB |
| S3 | Web chat for people | api, web | chat with clarify buttons, product cards, compromise block, trace panel | TestClient tests + manual check of the S2 queries in the browser |
| S4 | Eval on real queries | eval | frozen dataset v1, runner, baseline report | mutation check: randomly altered gold labels/predictions make the scorer fail; baseline pass rate recorded |
| S5 | Complex scenarios + tuning | taxonomy, executor, agent, eval | task tags, compound numeric filters, compatibility via catalog lookup | eval pass rate ≥ 80 % on holdout; no regression on S4 items |

## 4. Modules

| Module | What it does | Input | Output | Success check |
|---|---|---|---|---|
| catalog_prep | price list → one CSV per category (structure + common fields, no attributes) | `.xlsx`/`.xls` + layout profile in config | `data/catalog_ready/<category>.csv` | counts per section match; re-run identical; no product rows lost silently |
| extract | parse attributes from product names (config rules per category; LLM-assisted fill for rare gaps) | CSV rows + category config | attribute values with origin; unparsed report | golden rows match; coverage per attribute reported |
| db | ORM, migrations, import (EAV) | CSV + attributes | SQLite DB (`data/db/catalog.db`) | `alembic upgrade head`; DB counts = CSV; idempotent re-import |
| taxonomy | category graph for the LLM + validator | DB + category config | `taxonomy.json` + hash; validation errors with allowed values | every value finds ≥ 1 product; unknown name/value rejected |
| executor | validated filters → ORM query, counts, options, status, nearest match | category + filters | `{count, status, options, products}` | unit tests per operator/status on the real DB |
| llm | provider client behind one interface, configured by YAML | messages + tool schemas | model reply / tool calls | live smoke call per configured provider |
| agent | tool loop, dialog state in code, final reply | user text + session state | reply `{status, message, options, products}` + JSONL trace | live tests on simple queries; product ids ⊂ DB |
| api + web | HTTP chat endpoint and Jinja2 page | browser requests | rendered chat, buttons, cards | TestClient tests; manual flow check |
| eval | dataset tools, runner, metrics, mutation check | raw queries + gold labels | dataset v1, run reports | mutation check fails as expected; reproducible report |

## 5. Libraries

| Library | Purpose | Stage | Status |
|---|---|---|---|
| fastapi, uvicorn, jinja2 | API + server-rendered UI | S3 | installed |
| sqlalchemy, alembic | ORM, migrations (portable SQL) | S0 | installed |
| pydantic-settings, pyyaml | settings from env, YAML configs | S0 | installed |
| openpyxl, xlrd | `.xlsx` / `.xls` readers | S0 | installed |
| openai, httpx | OpenAI-compatible client; HTTP/TestClient | S2–S3 | installed |
| pytest, ruff, mypy, bandit, types-pyyaml | tests and gates (dev) | all | installed |
| python-multipart | HTML form posts (chat works without JS) | S3 | installed (v3.1) |
| rapidfuzz | fuzzy match of names/brands with typos | S1/S5 | installed (v3.1) |
| pytest-timeout | timeouts for live LLM tests (dev) | S2+ | installed (v3.1) |
| psycopg | Postgres driver | post-MVP | not needed now |
| llama-cpp-python | local LLM | post-MVP | not needed now |

Nothing is missing for S0–S4. New needs found during a stage go through @Planner with user ✅.

## 6. Folders and rule packs

Layout (D-024, D-026): `src/` = runtime modules as top-level packages (goes into the Docker image); `dev/` = development-only Python code (catalog build, eval; never imported by `src/`, not shipped); `scripts/dev/` = shell wrappers.

| Module | Working folders | Rule template |
|---|---|---|
| catalog_prep, extract, db import, taxonomy build | `dev/catalog_build/`, `config/price_lists/`, `config/categories/`, `data/catalog_ready/`, `data/db/`, `data/taxonomy/` | `backend-python/*`; domain rule `catalog-data.mdc` — drafted by @Planner at S0 |
| db (ORM, session) | `src/db/`, `alembic/` | `backend-python/*` |
| taxonomy runtime, executor | `src/catalog/` | `backend-python/*` (+ `catalog-data.mdc`) |
| llm, agent | `src/llm/`, `src/agent/`, `config/llm/`, `data/traces/` | `llm-wrapper-design.md`; domain rule `agent-runtime.mdc` — drafted by @Planner at S2 |
| api, web | `src/api/`, `src/web/{templates,static}/` | `frontend-jinja2/*` |
| eval | `dev/eval/`, `data/eval/` | domain rule `eval-data.mdc` — drafted by @Planner at S4 |
| all | `src/core/`, `tests/{unit,integration,live,web}/`, `scripts/dev/` | `backend-python/*`, `tooling-python-uv.md` |

Domain rules without a template are drafted by @Planner in the stage that needs them and applied after the stage is approved (D-025). Optional folders: `alembic/` only. Not used: `models/`, `notebooks/`, `deploy/`, root `static/`, `pptx-presentation`. Bootstrap rewrites `paths-access.mdc` and template-based rules; leftovers of earlier projects (wine, OCR, owner_eval, `/work/lct_vine_final`) are removed.

## 7. Decisions log

- D-001 (10-06): scope = the agent only; scrapers out.
- D-002 (10-06): catalog seeded from price lists via a CSV contract.
- D-003 (10-06): UI = FastAPI + Jinja2 + vanilla JS. Rejected: Streamlit.
- D-004 (10-07): SQLAlchemy + `DATABASE_URL`; SQLite default; portable SQL; EAV with numeric value + unit. Rejected: Postgres-first.
- D-005 (10-06): own agent loop, ≤ 6 steps. Rejected: LangChain.
- D-006 (10-06): `ask_user` = final reply with status `clarify`.
- D-007 (10-07): no stub LLM. Superseded in part by D-023.
- D-008 (10-07): category by section map; attributes by config rules. Extended by D-020.
- D-009 (10-06): LLM never writes SQL, never owns state; products come from the executor.
- D-010 (10-06): traces as JSONL in `data/traces/`.
- D-011 (10-07): primary catalog `1sm_price.xlsx`; one price column.
- D-012 (10-07): category = config bundle; adding one needs no code.
- D-013 (10-07): LLM behind a provider interface; local llama-cpp later.
- D-014 (10-07): eval = staged labeling (raw → normalized → gold → review → frozen). Refined by D-022.
- D-015 (10-07): provider/model only in `config/llm/`; one default per provider.
- D-016 (10-07): dependency installs need permission `all` on this host.
- D-017 (10-07): whole-build / review / upgrade requests → `out_of_scope` in MVP.
- D-018 (10-07): stages S0 data → S1 tools → S2 agent → S3 UI → S4 eval → S5 complex scenarios; task tags, compound filters, compatibility deferred to S5. Rejected: 9 small stages; eval before UI.
- D-019 (10-07): attribute set chosen at S0 planning from common shop filters (web research) and checked on our data. MVP goal: the scheme works, not completeness.
- D-020 (10-07): attributes missing from names may be filled with LLM help if such rows are few; origin is recorded.
- D-021 (10-07): brand/vendor is a filter attribute.
- D-022 (10-07): eval item = query (possibly multi-turn with clarification) + gold tool-call JSON + expected final result; the scorer must fail on randomly mutated labels/predictions.
- D-023 (10-07): agent tests and eval run live against the real API (network from code); no recorded cassettes; non-LLM modules are tested offline. Supersedes the cassette part of D-007.
- D-024 (10-07): runtime code in one package `src/catalog_agent/`; development-only code (catalog build, eval) in `dev/`, which imports from `src` but is never imported by it and is not shipped in Docker. Rejected: flat `src/{module}` with dev code mixed in.
- D-026 (10-07): no package wrapper — runtime modules sit directly in `src/` (`src/core`, `src/db`, …) and are imported as top-level packages with `src` on the path; `dev/` keeps its role from D-024. Supersedes the `src/catalog_agent/` part of D-024. Rejected: extra nesting `src/catalog_agent/`.
- D-025 (10-07): domain rules without a template are drafted by @Planner at the stage that needs them; bootstrap drafts only `paths-access`, `tooling` and template-based rules.

## 8. Risks and open points

Risks:
- R1 Network from Cursor agents may be blocked (installs needed `all`); code-level API calls are expected to work — if not, decide when it happens.
- R2 Names lack some facts (cores of new Intel CPUs, GPU TDP) → LLM-assisted fill, lower accuracy accepted for MVP.
- R3 Real forum queries are mostly whole builds → few usable single-part items; derived and synthetic items needed.
- R4 Small holdout → noisy pass rate; repeat runs.
- R5 Provider default models may be renamed → verified at S2.

Open points for @Planner:
- S0: attribute list per category (web research of shop filters + check on data); CSV columns; extraction rule format; coverage/golden thresholds; which gaps get LLM fill; DB schema details; taxonomy JSON shape; reachability test definition.
- S1: tool set and signatures (`search`, `get_options`, `get_products`, `find_nearest`); statuses and thresholds; relaxation order; name/brand token match.
- S2: provider defaults to verify; prompt and few-shot; state operations; the 15–20 simple test queries and their pass rule; trace fields.
- S3: session handling; which trace details to show.
- S4: dataset format (turns, gold tool-call JSON, expected result image), labeling workflow (LLM pre-label + human review), dev/holdout split, metrics and pass rule, mutation operators, repeat count.
- S5: tag rules, compound filters, compatibility via catalog lookup, holdout target confirmation.
