# MASTERPLAN — Catalog search agent (PC components)

## 0. Header

- Version: v3.3 · Status: APPROVED (user ✅ 2026-10-10) · Date: 2026-10-10 · Author: @Architect
- Inputs: `docs/tz.md`, `docs/agent_draft.md`, `docs/1sm_price.xlsx` (catalog, 2026-10-06), `docs/vist-price-190118 .xls` (structure example only), `agent_docs/drafts/eval_query_samples.md` (22 raw queries).
- Detail: `agent_docs/plans/system_design.md` (modules, data flow), `agent_docs/contracts/` (boundaries). Both DRAFT; @Planner refines them per stage.

Changelog:
- v1 (2026-10-06): first draft.
- v2 (2026-10-07): catalog = `1sm_price.xlsx`, CSV contract, extraction design, eval pipeline, 9 stages.
- v2.1 (2026-10-07): deps installed, provider registry, eval aligned with real samples.
- v3 (2026-10-07): rewritten in the short format: 6 large stages (UI before eval, complex scenarios deferred to S5), modules with input/output/check, stage-level detail moved to open points; no cassettes — agent tests are live; eval keeps tool-call JSON + final result + mutation check. Layout `src/catalog_agent/` (runtime) + `dev/` (dev-only); domain rules drafted per stage.
- v3.1 (2026-10-07): user ✅ extra packages installed: python-multipart, rapidfuzz, pytest-timeout (dev). Later packages are requested by @Planner per stage.
- v3.2 (2026-10-07): flat `src/` layout without the `catalog_agent` package level (D-026); planned tree added to `manuals/architecture.md`.
- v3.3 (2026-10-10, user ✅): after S2 — no compromise / nearest match / relaxation in MVP (D-027); S3 and S4 run in parallel on a pinned S2 agent baseline (D-028, amends D-018 order); provider facts: qwen default on the dev host, eval may run from Colab with notebooks under `dev/eval/` (D-029); S0–S2 open points closed; risks R1/R5 updated, R6–R7 added.

## 1. Goal

A chat agent that turns a Russian free-text request ("видюха 5070 от Palit", "SSD на терабайт") into a validated catalog query and returns real products, asking for clarification when the request is underspecified or nothing fits (tz.md "Концепция"; the nearest-match offer of the spec is not in MVP, D-027).

- **MVP:** 5 categories (`gpu`, `cpu`, `motherboard`, `ram`, `storage`) from one price list; simple exact and incomplete requests; web chat; eval on real queries.
- **Later (S5 and beyond):** task/tag scenario ("для локальных LLM"), compound numeric filters, compatibility ("материнка под Ryzen 5 7600 с 4 слотами"), more categories (config only), local LLM (llama-cpp), Postgres. Nearest match / relaxation — only on a new user decision (D-027).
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
| LLM provider/model | only via `config/llm/`; one default model per provider; real API, no stubs; dev-host default `qwen/qwen-plus` | D-013, D-015, D-023, D-029 |
| Nearest match when nothing fits (tz.md "Концепция") | spec change: not in MVP; empty → `clarify(empty)` "change filters", too many → `clarify(too_many)` | D-027 |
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
| S1 | Query tools without LLM | executor | tools return correct counts, products, options, statuses on the S0 DB | pytest on the real DB: each operator, each status|
| S2 | Agent on simple exact/incomplete requests | llm, agent | agent picks category + filters for simple requests, asks when underspecified, never invents products | live pytest on 15–20 simple queries; trace review; product ids ⊂ DB |
| S3 | Web chat for people (parallel with S4) | api, web | chat renders every `agent_reply` status: clarify buttons, product cards, trace panel | TestClient tests per status + manual check of the S2 queries in the browser |
| S4 | Eval on real queries (parallel with S3) | eval | frozen dataset v1, runner (calls the agent directly, no UI), baseline report on the pinned S2 agent | mutation check: randomly altered gold labels/predictions make the scorer fail; baseline pass rate recorded with the agent snapshot id |
| S5 | Complex scenarios + tuning | taxonomy, executor, agent, eval | task tags, compound numeric filters, compatibility via catalog lookup | eval pass rate ≥ 80 % on holdout; no regression on S4 items |

## 4. Modules

| Module | What it does | Input | Output | Success check |
|---|---|---|---|---|
| catalog_prep | price list → one CSV per category (structure + common fields, no attributes) | `.xlsx`/`.xls` + layout profile in config | `data/catalog_ready/<category>.csv` | counts per section match; re-run identical; no product rows lost silently |
| extract | parse attributes from product names (config rules per category; LLM-assisted fill for rare gaps) | CSV rows + category config | attribute values with origin; unparsed report | golden rows match; coverage per attribute reported |
| db | ORM, migrations, import (EAV) | CSV + attributes | SQLite DB (`data/db/catalog.db`) | `alembic upgrade head`; DB counts = CSV; idempotent re-import |
| taxonomy | category graph for the LLM + validator | DB + category config | `taxonomy.json` + hash; validation errors with allowed values | every value finds ≥ 1 product; unknown name/value rejected |
| executor | validated filters → ORM query, counts, options, status| category + filters | `{count, status, options, products}` | unit tests per operator/status on the real DB |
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
| eval | `dev/eval/` (incl. Colab notebooks/launcher, D-029), `data/eval/` | domain rule `eval-data.mdc` — drafted by @Planner at S4 |
| all | `src/core/`, `tests/{unit,integration,live,web}/`, `scripts/dev/` | `backend-python/*`, `tooling-python-uv.md` |

Domain rules without a template are drafted by @Planner in the stage that needs them and applied after the stage is approved (D-025). Optional folders: `alembic/` only. Not used: `models/`, root `notebooks/` (eval notebooks live under `dev/eval/`, D-029), `deploy/`, root `static/`, `pptx-presentation`. Bootstrap rewrites `paths-access.mdc` and template-based rules; leftovers of earlier projects (wine, OCR, owner_eval, `/work/lct_vine_final`) are removed.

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
- D-018 (10-07): stages S0 data → S1 tools → S2 agent → S3 UI → S4 eval → S5 complex scenarios; task tags, compound filters, compatibility deferred to S5. Rejected: 9 small stages; eval before UI. Order amended by D-028 (S3 ∥ S4).
- D-019 (10-07): attribute set chosen at S0 planning from common shop filters (web research) and checked on our data. MVP goal: the scheme works, not completeness.
- D-020 (10-07): attributes missing from names may be filled with LLM help if such rows are few; origin is recorded.
- D-021 (10-07): brand/vendor is a filter attribute.
- D-022 (10-07): eval item = query (possibly multi-turn with clarification) + gold tool-call JSON + expected final result; the scorer must fail on randomly mutated labels/predictions.
- D-023 (10-07): agent tests and eval run live against the real API (network from code); no recorded cassettes; non-LLM modules are tested offline. Supersedes the cassette part of D-007.
- D-024 (10-07): runtime code in one package `src/catalog_agent/`; development-only code (catalog build, eval) in `dev/`, which imports from `src` but is never imported by it and is not shipped in Docker. Rejected: flat `src/{module}` with dev code mixed in.
- D-026 (10-07): no package wrapper — runtime modules sit directly in `src/` (`src/core`, `src/db`, …) and are imported as top-level packages with `src` on the path; `dev/` keeps its role from D-024. Supersedes the `src/catalog_agent/` part of D-024. Rejected: extra nesting `src/catalog_agent/`.
- D-025 (10-07): domain rules without a template are drafted by @Planner at the stage that needs them; bootstrap drafts only `paths-access`, `tooling` and template-based rules.
- D-027 (10-10): MVP has no compromise / nearest match / filter relaxation. Empty result → `clarify(empty)` asking to change filters; too many → `clarify(too_many)`; status `compromise` removed from `agent_reply`. Why: user decision in S1 (no relaxation) and S2 (no compromise) — predictable answers, no substituted products. Rejected: nearest-match block from tz.md, automatic relaxation order. Changes the spec (§ 2) and the S3 row.
- D-028 (10-10): S3 (UI) and S4 (eval) run in parallel after S2. Amends the order part of D-018 (the "eval before UI" rejection no longer holds); D-018 stays for history. Why: disjoint folders (S3: `src/api`, `src/web`, `tests/web`; S4: `dev/eval`, `data/eval`), the eval runner calls the agent in-process (`handle_turn`), and no S4 step needs the UI — gold review goes through review sheets in `data/eval/work/`, not the browser. Baseline rule: the S4 baseline is measured on a pinned agent snapshot = S2 state (commit `0d471d0` "stage 2 complete" + prompt versions + `config/agent.yaml` + `config/llm/` + taxonomy hash, recorded in the run report). S3 does not change agent behaviour or the `agent_reply` shape; any change under `src/agent`, `src/llm`, `src/catalog`, prompts, `config/agent.yaml`, `config/llm/` or the catalog data during S3/S4 → new snapshot id and a re-run of the baseline, both results kept. Rejected: strict S3 → S4 (blocks eval on a UI it does not use); eval through the HTTP API.
- D-029 (10-10): provider facts after S2. The dev host is region-blocked for openai / nvidia / gemini; task configs default to `qwen` / `qwen-plus` (config change only, D-015 holds). Production target: European server. S4 model comparison may run from Google Colab via a thin launcher/notebook under `dev/eval/` (dev-only, keys from Colab secrets, results exported to `data/eval/results/` format); every candidate model passes the S2 live pack before the full eval. Rejected: root `notebooks/` folder. Input: `agent_docs/drafts/tickets/s4_eval_in_colab_and_llm_choice.md`.

## 8. Risks and open points

Risks:
- R1 Network from Cursor agents may be blocked (installs needed `all`). Confirmed in S2: the dev host is region-blocked for openai / nvidia / gemini; only qwen works (D-029).
- R2 Names lack some facts (cores of new Intel CPUs, GPU TDP) → LLM-assisted fill, lower accuracy accepted for MVP.
- R3 Real forum queries are mostly whole builds → few usable single-part items; derived and synthetic items needed.
- R4 Small holdout → noisy pass rate; repeat runs.
- R5 Provider default models may be renamed → seen in S2 (gemini default id stale); recheck from a non-blocked host.
- R6 qwen runs on a free quota → a large eval may exhaust it; budget repeats or run from Colab with another provider.
- R7 Parallel S3/S4: an agent change made for the UI silently shifts the eval baseline → snapshot rule of D-028.

Open points for @Planner:
- S0–S2: closed (see `plans/stage_0..2.md`); S1 dropped `find_nearest` and relaxation (D-027).
- S3: session handling; which trace details to show; clarify-button payload reaches `handle_turn` as plain user text (keeps the agent input and the S4 baseline unchanged) or as a structured choice (then agent change → D-028 re-baseline); stale `compromise` / relax-order wording in `system_design.md` (api+web output, taxonomy input) and in `contracts/taxonomy.md`, `contracts/db_schema.md`.
- S4: dataset format (turns, gold tool-call JSON fitting the dual agent: classifier disposition/category + search calls + `finish`, expected result image), labeling workflow (LLM pre-label + human review via sheets), dev/holdout split, metrics and pass rule, mutation operators, repeat count; agent snapshot id in reports (D-028); Colab launcher path and tracked/outputs-stripped policy as a `Project folders` row; provider shortlist and quota budget (D-029, ticket).
- S5: tag rules, compound filters, compatibility via catalog lookup, holdout target confirmation.
