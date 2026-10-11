# Stage 4 — Eval on real queries (Colab harness)

Status: INSTRUCTIONS_READY (2026-10-11, Phase A ✅ + Phase B). Masterplan v3.3 row S4 (parallel with S3, D-028). Depends on S2 DONE (agent baseline commit `0d471d0`).
Inputs: user answers Q1–Q18 (2026-10-11), Phase A ✅ (2026-10-11), ticket `agent_docs/drafts/tickets/s4_eval_in_colab_and_llm_choice.md`, `agent_docs/drafts/eval_query_samples.md` (+ § S4 research), S2 pack `agent_docs/drafts/stage_2_live_queries.md`, dataset draft `agent_docs/drafts/eval_dataset_v1_draft.csv`.
Instructions → `coder_4.md`, `tester_4.md`. Backend ticket deferred.
Changelog:
- Phase A pass 1 (2026-10-11): Colab-first eval with a minimal harness; SQL oracle over CSV; separate tool vs retrieval scoring; backend lookup split into a parallel ticket.
- Phase A ✅ (2026-10-11): real-agent Colab bundle approved; catalog.db + CSV oracle; scoring rules; ~46 cases. Ticket `s4_product_lookup` **deferred** until S3 backend changes are clearer.
- Phase B (2026-10-11): dataset draft (46 cases / 53 turns); coder/tester instructions; `eval-data.mdc` + `paths-access` Project folders draft; temporary eval-local id→SKU join until the ticket.

## 0. Scope

Masterplan S4 exit: frozen dataset v1, runner calling the agent directly (no UI), baseline report on the pinned agent; mutation check makes the scorer fail on altered labels/predictions.

**In scope**
- Dataset v1 (~40–50 cases, CSV, one row per turn) built from the S2 scenarios, worked out in more depth, plus web-derived queries adapted to our 5 categories.
- Per search turn: gold tool call (category + filters + whether `get_products` must run) **and** an SQL query over the catalog CSV whose result = expected SKU set.
- Eval code in `dev/eval/` (tested locally, offline); Colab package in `dev/colab_eval/` (notebook + generated `catalog_agent/` folder the user copies to Google Drive).
- One run per provider: openai, nvidia, gemini with registry default models; resumable, never overwrites earlier results.
- Results split into a machine table (scores) and a human table (query + full product lines found).

**Out of scope**
- Any agent / prompt / tool change (D-028 baseline stays valid).
- Backend lookups `skus_by_ids` / `products_by_ids` — implemented by the parallel ticket `agent_docs/drafts/tickets/s4_product_lookup.md` (S4 harness consumes them).
- qwen runs (user saves quota; may run locally later), model comparison beyond defaults (after the first results).
- Human evaluation through the S3 UI by colleagues — follow-up after S3 (§ 9).
- Masterplan edits: deviations are recorded here and in the stage report for @Architect (§ 8).

## 1. Decisions (user answers 2026-10-11)

| # | Decision |
|---|---|
| Q1 | SKU = `products.source_id` (shop code, unique in DB and CSV). |
| Q2/Q3 | The agent is unchanged: it sees only counts; ids stay in code memory. Eval converts ids → SKU / full rows. Ticket `s4_product_lookup` is **deferred** (wait for S3 backend); until then `dev/eval` uses a harness-local ORM join on `products` (not `src/catalog/lookup.py`). Dataset freeze / SQL oracle need only CSV. |
| Q4 | `dev/colab_eval/` holds the notebook and `catalog_agent/`; the user copies `catalog_agent/` to `MyDrive/catalog_agent`. Inside: `catalog/` (CSV, optional `1sm_price.xlsx`, DB), `dataset/` (CSV), `results/<provider>/`. Colab secrets: `OPENAI_API_KEY`, `NVIDIA_API_KEY`, `GEMINI_API_KEY`. First notebook cell lists models per provider; the user comments out a broken provider. |
| Q5 | No `uv`, no exported requirements in Colab. Minimal installs: only what the harness imports and Colab lacks (expected: `rapidfuzz`, `pydantic-settings`; `openai`, `pydantic`, `sqlalchemy`, `pyyaml`, `pandas`, `sqlite3` are normally preinstalled — the cell installs only missing ones). Project packages may be installed in Colab without extra approval; nothing else. |
| Q6/Q8 | No xlsx parsing in Colab. The agent uses a prebuilt `catalog.db` (copied, built locally by the tested S0 pipeline); the SQL oracle runs over the CSV loaded into in-memory SQLite (stdlib `csv` + `sqlite3`; pandas only for display). |
| Q7/Q17 | Providers for the first run: openai, nvidia, gemini, registry default models. qwen not used. Cheap vs expensive model comparison later. |
| Q9 | Gold filters through the executor must give exactly the SQL set (gate before freeze). Result sets stay small: `results` cases ≤ 10 items; `too_many` cases use small categories / narrow filters so that the set is easy to check by hand (target ≤ 25). |
| Q10 | Score both filters (tool check) and SKU set (retrieval check); mismatches are reviewed case by case. |
| Q11 | Retrieval = SKU set produced by the agent's final search filters vs expected SKU set. Human/LLM review of full product lines happens outside Colab on the human table. |
| Q12/Q13 | Planner drafts texts + gold calls + SQL; a script fills expected SKUs from SQL; the user reviews one review sheet; then freeze v1. No LLM pre-labeling. |
| Q14 | Web research done (§ 3); open datasets are used as phrasing sources, slang checked by the user. |
| Q15 | Holdout decided after collection (§ 3.3). |
| Q16 | One run per provider; before running, existing results are detected and done cases skipped; nothing is overwritten; quota errors leave the case re-runnable next day. |
| Q18 | All changes live in this stage; masterplan notes for @Architect in the stage report. |

## 2. Architecture

### 2.1 Harness choice: reuse `src/` (copied into the bundle), not a standalone re-implementation

The object under test is our agent, so Colab must run the real `handle_turn` with the real executor, prompts and `config/agent.yaml`. A standalone runner would re-implement the agent and evaluate something else. The runtime modules (`core`, `db`, `catalog`, `llm`, `agent`) need only `pydantic`, `pydantic-settings`, `sqlalchemy`, `openai`, `pyyaml`, `rapidfuzz` — no fastapi, alembic, openpyxl, linters or tests. So the bundle copies `src/{core,db,catalog,llm,agent}` + `config/agent.yaml` + `config/llm/` + prompts + `dev/eval/` (harness) and nothing else.

Constraints on `dev/eval/` modules that run in Colab (`dataset`, `oracle`, `runner`, `score`, `report`, `probe`, `providers`): import only stdlib, the runtime modules above, `sqlalchemy`, `openai` (and `pandas` only behind an optional display helper). They must not import `dev.catalog_build`, `alembic`, `openpyxl`, `fastapi`, `pytest`. The bundle builder (`dev/eval/bundle.py`) runs locally only.

Provider switching without touching `config/llm/*.yaml`: the harness builds `OpenAICompatibleClient` instances itself from `config/llm/providers.yaml` (base_url, default model, key env) + task YAML (temperature, retries, prompt) and passes them to `build_runtime(classify_client=…, search_client=…, single_client=…, traces_dir=…)`. Model override per run is a notebook parameter.

Paths: `core.settings.PROJECT_ROOT` = parent of `src/`, so the bundle root = `catalog_agent/` keeps the same relative layout (`src/`, `config/`). DB via `DATABASE_URL=sqlite:////content/drive/MyDrive/catalog_agent/catalog/catalog.db` set by the notebook.

### 2.2 Bundle layout (generated by `python -m dev.eval bundle`)

```
dev/colab_eval/
  eval_colab.ipynb              # tracked, outputs cleared; all paths under /content/drive/MyDrive/catalog_agent
  catalog_agent/                # generated, gitignored; user copies it to MyDrive/catalog_agent
    bundle_meta.json            # git HEAD + dirty flag, sha256 of prompts / agent.yaml / llm configs / db / dataset, taxonomy sha256, build time
    src/{core,db,catalog,llm,agent}/   # copies
    config/agent.yaml, config/llm/*.yaml
    dev/__init__.py, dev/eval/  # harness copy
    catalog/                    # *.csv (5), catalog.db, taxonomy.sha256, 1sm_price.xlsx (optional, for humans)
    dataset/dataset_v1.csv      # copy of data/eval/dataset/v1/dataset_v1.csv
    results/                    # created in Colab: results/<provider>/<model>/<dataset_version>/
```

Builder checks before writing: DB per-category counts = CSV rows; taxonomy built from the DB = `data/taxonomy/taxonomy.sha256`; dataset passes the gate (§ 4.3). Rebuilding replaces generated code/catalog/dataset but never touches `results/`.

### 2.3 Notebook cells

1. Mount Drive; `ROOT = /content/drive/MyDrive/catalog_agent`; `sys.path` ← `ROOT/src`, `ROOT`.
2. Install missing packages (check import first; pip only for missing ones).
3. Load secrets `OPENAI_API_KEY`, `NVIDIA_API_KEY`, `GEMINI_API_KEY` into `os.environ` (never printed).
4. Probe: for each provider in a Python list (user comments out lines) — list `/models` (count + whether default model is present) and one tiny tool-call smoke with the default model. Prints a table: provider / model / models_ok / tool_call_ok / error.
5. Run: for each enabled provider → `dev.eval.runner.run(provider, model=None, dataset=…, results_root=…)`; prints done / skipped / errors.
6. Score + report: writes machine and human tables + summary per provider; shows the summary table (pandas display).

### 2.4 Run and resume rules

- Run folder: `results/<provider>/<model_slug>/<dataset_version>/` (no timestamp, so the next day's launch resumes the same folder).
- `turns.jsonl` — append-only raw log, one line per executed case attempt (all turns of the case, replies, tool events, final `applied`, delivered ids, matched ids, SKUs, product lines, errors, timing, tokens). Never rewritten.
- Resume: a case is done if its latest attempt has no `run_error`. Done cases are skipped. Cases whose latest attempt hit a provider error (agent status `error`, or exception) are retried on the next launch.
- Stop early after `max_consecutive_errors` (default 3) provider errors — likely quota exhaustion; message tells the user to retry tomorrow.
- Derived files (`machine.csv`, `human.csv`, `summary.md`, `run_meta.json`) are regenerated from `turns.jsonl` (latest attempt per case); regeneration is not overwriting results.
- Traces: `traces/` inside the run folder (`build_runtime(traces_dir=…)`).
- Multi-turn cases run all turns in one `SessionState`; resume granularity = case.

## 3. Dataset v1

### 3.1 Sources

| Source | Use |
|---|---|
| S2 pack Q01–Q20, M1–M3 | scenario skeleton S1–S15; each scenario gets 2–5 variants (slang, typos, numbers, ranges, `$in`, price) |
| `eval_query_samples.md` (22 forum posts) | mostly whole builds / reviews / upgrades → `multiclass_unsupported` / `out_of_scope` cases; single-part fragments (overclockers-2, dns-4, vk-2) adapted to search cases |
| Web research 2026-10-11 (§ S4 research in `eval_query_samples.md`) | Russian single-part phrasing (cyberforum, overclockers, r/RuPC titles) |
| Open datasets as phrasing patterns | Amazon ESCI (Apache-2.0, real EN/ES/JA shopping queries — short spec queries like "rtx 3060 12gb"); WebShop instructions (attribute + "price lower than X"); ShoppingBench (tool-calling shopping agent with budget constraints). Translated / adapted by the Planner, slang checked by the user. No bulk download; no Russian open hardware-query dataset was found (marketplace bases are paid or need scraping). |

Every case records `source_type` (`s2_pack` / `forum` / `dataset_pattern` / `derived`) and `source_ref` (URL or S2 id).

### 3.2 Composition (~46 cases; may grow if research yields more)

| Group | Scenarios | Cases | Notes |
|---|---|---|---|
| Pre-gate | S15 | 3 | empty, JSON object, base64 |
| Out of scope | S1 | 3 | incl. price-trend forecast from forums |
| Unsupported category | S2 | 3 | PSU, cooler, case |
| Multi-category / whole build | S3 | 4 | 2 forum builds |
| Single-turn results | S7, S8, S12 | 15 | 3 per category; slang, typos, ranges, `$in`, price; ≤ 10 items each |
| Too many | S4 | 5 | small sets (≤ 25), easy to check |
| Empty | S6 | 4 | nonexistent model, impossible price |
| Multi-turn refine | S5, S10 | 5 | too_many → refine → results |
| Multi-turn category switch | S9 | 2 | empty → other category |
| Multi-turn second empty | S11 | 2 | |

No seeded sessions: every multi-turn case starts from an empty session.

### 3.3 Holdout (answer to Q15)

A holdout is a part of the dataset nobody looks at while tuning prompts/config (S5). Tuning on the dev part tends to fit those exact phrasings; the holdout score shows whether the improvement generalises. With ~46 cases a holdout of ~10 is noisy, so: if research gives ≥ 60 cases → mark ~15 as `split=holdout` (stratified by group); otherwise v1 is all `dev` and the holdout is collected fresh at S5 (e.g. from colleagues' UI queries, § 9).

### 3.4 Format

`data/eval/dataset/v1/dataset_v1.csv` (UTF-8, one row per turn) + `manifest.json`. Columns and rules → contract `eval_dataset`.

## 4. Oracle, gate, scoring

### 4.1 SQL oracle

- CSV of each category → table named by slug in in-memory SQLite; columns = CSV headers (`base_clock_ghz`, `vram_gb`, `capacity_gb`, …); numeric columns typed REAL (numbers parsed), empty cells NULL, `integrated_graphics`/`wifi` as 0/1.
- `exp_sql` must be `SELECT source_id FROM <slug> WHERE …` (single SELECT, read-only; harness rejects anything else).
- Independent of EAV and of the executor; readable for the human reviewer.

### 4.2 Fill + gate (local, before freeze)

1. `dev.eval fill-oracle` → `exp_skus`, `exp_count` from `exp_sql`.
2. `dev.eval validate` → for every search turn: `exp_filters` valid for `exp_category` (taxonomy validator) and executor set (by `source_id`) == SQL set; `results` turns have 1 ≤ count ≤ 10; `too_many` turns 11 ≤ count ≤ 25 (configurable); `empty` turns count 0; non-search turns have empty filters/SQL. Any failure → label fixed before freeze.
3. Review sheet `data/eval/work/review_v1.csv`: case, turn, text, expected status, filters, SQL, count, product names of the expected set (from CSV) → user review → freeze (manifest gets sha256 and the taxonomy hash).

### 4.3 Per-turn checks (machine)

| Check | Rule |
|---|---|
| status | `status` (+ `reason`) == expected |
| classifier | `disposition` + `category` from the trace == expected (turns that ran the classifier) |
| tool: filters | agent's final search `applied` == `exp_filters`, both canonicalised by the validator (enum spelling, numbers as float, single-value `$in` ≡ `$eq`, `$in` as a set) |
| tool: get_products | `get_products` executed iff `exp_get_products` (rejected `get_products_forbidden` counts as "called" — reported separately) |
| retrieval: set | SKUs of all products matching the agent's final `applied` (harness calls `get_products` without limit on the same DB, then `skus_by_ids`) == `exp_skus` |
| retrieval: delivered | `results` turns: delivered SKUs ⊆ `exp_skus` and == `exp_skus` when `exp_count ≤ max_ids` |

Metrics per run: status accuracy; classifier accuracy; filter exact-match rate + key-level precision/recall; get_products correctness; retrieval set exact-match rate + mean Jaccard / precision / recall; case pass rate (all turns, all checks); `run_error` count (excluded from rates). Breakdown by group and category. Cases where tool check and retrieval check disagree are listed for manual review (Q10).

### 4.4 Mutation check (offline test)

Operators on gold or prediction: drop a filter, replace a filter value, change category, change status/reason, flip `get_products`, remove / add one SKU. Each mutated case must fail the corresponding check; the unmutated case must pass.

### 4.5 Human table

`human.csv`, long format: `case_id, turn, user_text, status, reason, message, applied, count, rank, source_id, name, price, availability, in_expected` — one row per found product (matched set for search turns, capped at 25 rows per turn), one row with empty product columns for turns without products. Built from `products_by_ids` (ticket). Separate from `machine.csv` (Q11).

## 5. Artifacts

| Path | Owner | Git |
|---|---|---|
| `dev/eval/` — `__main__` (`fill-oracle`, `validate`, `review-sheet`, `freeze`, `bundle`, `score`), `dataset.py`, `oracle.py`, `providers.py`, `probe.py`, `runner.py`, `score.py`, `report.py`, `bundle.py` | @Coder | tracked |
| `dev/colab_eval/eval_colab.ipynb` | @Coder | tracked, outputs cleared |
| `dev/colab_eval/catalog_agent/` | `dev.eval bundle` + Colab | ignored |
| `data/eval/dataset/v1/{dataset_v1.csv, manifest.json}` | `dev/eval` + user review | tracked |
| `data/eval/work/review_v1.csv` | `dev/eval` | ignored |
| `data/eval/results/<provider>/<model>/<version>/` | user copies back from Drive | ignored |
| `agent_docs/drafts/eval_dataset_v1_draft.csv` | @Planner (Phase B) | tracked |
| `tests/unit/test_eval_*.py`, `tests/integration/test_eval_*.py` | @Tester | tracked |
| `manuals/eval_colab.md` (+ index, README link) | @Coder | tracked |
| `agent_docs/drafts/cursor_rules/rules/{paths-access.mdc (Project folders rows), eval-data.mdc}` | @Planner (Phase B) | tracked |

New folder (approved by the user in Q4): `dev/colab_eval/` — Colab package; writer @Coder (notebook) + bundle builder (generated `catalog_agent/`); notebook tracked, `dev/colab_eval/catalog_agent/` ignored (`.gitignore` + `.cursorindexingignore`).

## 6. Work order

| Step | Who | Depends on |
|---|---|---|
| T1 ticket `s4_product_lookup` | deferred | after S3 backend clarity |
| D1 dataset draft | @Planner (done: `eval_dataset_v1_draft.csv`) | Phase A ✅ |
| C1 `dev/eval` oracle + fill + validate + review sheet + freeze (+ temporary id→SKU join in harness) | @Coder | — |
| D2 gate + user review + freeze v1 | @Coder runs, user reviews | D1, C1 |
| C2 runner, score, report, probe, providers, bundle, notebook, manual | @Coder | C1 (temp join OK; replace with ticket later) |
| Test: offline units + integration (gate, resume, FakeLLM bundle smoke) | @Tester | C1, C2 |
| R1 Colab run (openai / nvidia / gemini, one run each) | user | D2, C2 |
| R2 baseline report `agent_docs/reports/eval_s4_baseline.md` | @Tester | R1 |

## 7. Done when

- Dataset v1 frozen: gate green, user review done, manifest with taxonomy hash.
- Offline checks green (`scripts/dev/check.sh`), incl. mutation check.
- Bundle builds; notebook runs end-to-end in Colab for at least one provider; resume verified (second launch skips done cases, no overwrite).
- Baseline report per provider with snapshot id (`bundle_meta.json`) and machine metrics; human table delivered for review.
- Contract `eval_dataset` → STABLE.

## 8. Notes for @Architect (masterplan v3.4 candidates)

- D-029: Colab is the primary eval venue (not only model comparison); bundle = runtime `src/` copy + prebuilt DB + CSV.
- D-022: expected result = full SKU set from an SQL oracle over CSV (not anchor ids / min count); tool and retrieval scored separately.
- New non-tool catalog lookups (`skus_by_ids`, `products_by_ids`) via ticket; agent snapshot unchanged (user Q3).
- New folder `dev/colab_eval/`; § 6 layout row.

## 9. Follow-ups

- Human eval: colleagues query through the S3 UI; their queries + verdicts feed dataset v2 / S5 holdout.
- Model comparison (cheap vs expensive per provider) after first results; qwen run locally if quota allows.
- HTTP endpoint for product lookup — S3 (ticket part B).

## 10. Open questions

None blocking for coding. User review of `eval_dataset_v1_draft.csv` happens after `fill-oracle` / `validate` (D2). Ticket T1 remains deferred.
