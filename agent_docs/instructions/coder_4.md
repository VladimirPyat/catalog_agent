# Coder instructions — Stage 4 (eval + Colab harness)

Status: **INSTRUCTIONS_READY** (2026-10-11, Phase A ✅). Plan → `agent_docs/plans/stage_4.md`. Contract → `eval_dataset` (REFINED). Dataset draft → `agent_docs/drafts/eval_dataset_v1_draft.csv`.
Run mode: offline in sandbox. No live LLM on the blocked host. Colab runs are done by the user. Prefer sandbox wrappers (`scripts/dev/*`). Do **not** switch Run Mode unless bundling forces Drive I/O outside the workspace (it should not).

## Context

S2 delivered the agent (`handle_turn`, traces with `tool_events`). S4 adds: dataset tools, SQL oracle over CSV, runner/scorer, Colab package that copies the **real** runtime modules (not a simplified agent). Agent / prompts / `config/agent.yaml` / tool shapes stay unchanged (D-028 snapshot).

**Deferred:** ticket `agent_docs/drafts/tickets/s4_product_lookup.md` (`skus_by_ids` / `products_by_ids` in `src/catalog/`). Until it lands, put a **temporary harness-local** id→SKU / id→product-row helper inside `dev/eval/` only (ORM read of `products` / attributes). Do **not** add `src/catalog/lookup.py` in this stage. Mark the temp helper with a short comment `TODO(s4_product_lookup)`.

Read before coding: `stage_4.md`, `contracts/eval_dataset.md`, `contracts/tools_api.md`, `contracts/agent_reply.md`, dataset draft CSV, `llm-wrapper-design.mdc` (provider clients only).

Write scope: `dev/eval/`, `dev/colab_eval/eval_colab.ipynb`, `.gitignore` / `.cursorindexingignore` lines for new ignored trees, `manuals/eval_colab.md` + links in `manuals/index.md` and root `README.md`, «Структура проекта» row in `manuals/architecture.md` for `dev/colab_eval/`. Copy dataset draft into `data/eval/dataset/v1/` only after validate+user review (or leave freeze as an explicit last step the user triggers).

Do **not** edit: `src/agent/`, `src/llm/prompts/`, `config/agent.yaml`, `config/llm/*.yaml` (except if a path override for Colab is passed as env / CLI — prefer CLI), `tests/` (@Tester), `.cursor/`, lockfiles. No new Python dependencies in `pyproject.toml` (stdlib + already installed: sqlalchemy, openai, pydantic, pyyaml, rapidfuzz, pandas optional).

Conventions: docstrings Russian; identifiers/comments English; full type hints; `src/` never imports `dev`.

## Steps

### 1. Package `dev/eval/`

CLI: `uv run --locked python -m dev.eval <cmd>` with subcommands:

| Cmd | Role |
|---|---|
| `fill-oracle` | read dataset CSV → fill `exp_count` / `exp_skus` from SQL oracle |
| `validate` | gate: filters valid + executor `source_id` set == SQL set; count bands (`results` 1…10, `too_many` 11…25, `empty` 0) |
| `review-sheet` | write `data/eval/work/review_v1.csv` (query, filters, SQL, count, product names from CSV) |
| `freeze` | copy validated CSV + `manifest.json` (sha256, taxonomy sha256, price_list_date) into `data/eval/dataset/v1/` |
| `bundle` | build `dev/colab_eval/catalog_agent/` (see § 4) |
| `score` | regenerate `machine.csv` / `human.csv` / `summary.md` from a `turns.jsonl` |
| `run` | local runner (optional smoke with FakeLLM or one provider if keys exist) |

Modules (suggested): `oracle.py`, `dataset.py`, `providers.py`, `probe.py`, `runner.py`, `score.py`, `report.py`, `bundle.py`, `idmap.py` (temporary joins), `__main__.py`.

Oracle rules: contract `eval_dataset` — `source_id` stays **TEXT** (leading zeros). One `SELECT source_id FROM <slug> …` only.

Canonical filters for scoring: run both expected and actual through `validate_filters` / applied form; single-value `$in` ≡ `$eq`; `$in` compared as a set; numbers as float.

### 2. Temporary id map (`dev/eval/idmap.py`)

- `skus_by_ids(session, ids) -> list[str]` and `products_by_ids(session, ids) -> list[dict]` — same shapes as the deferred ticket, but **only** under `dev/eval/`.
- Order = input order; unknown / soft-deleted → error listing ids.
- Used by runner/scorer for `matched_skus`, `delivered_skus`, human table. Replace with `catalog.lookup` when ticket lands.

### 3. Runner + score + resume

- Drive agent via `handle_turn` + `build_runtime` with **injected** clients from `providers.py` (read `config/llm/providers.yaml` + task YAML; keys from env). Do not edit task YAML to switch provider.
- Providers for Colab first run: `openai`, `nvidia`, `gemini` (registry default models). Skip `qwen`.
- Run folder: `results/<provider>/<model_slug>/<dataset_version>/`.
- Append-only `turns.jsonl`; never overwrite. Skip cases whose latest attempt has no `run_error`. After `max_consecutive_errors` (default 3) stop.
- Extract tool events from the agent trace (`tool_events`). Retrieval set = call `get_products` without limit on final `applied`, then idmap → SKUs; compare to `exp_skus`.
- Unexpected `get_products` (including rejected `get_products_forbidden`) fails `gp_ok` when `exp_get_products=no`.
- Taxonomy hash mismatch vs manifest → refuse to run.

### 4. Colab bundle + notebook

`python -m dev.eval bundle` writes `dev/colab_eval/catalog_agent/`:

- Copies: `src/{core,db,catalog,llm,agent}/`, `config/agent.yaml`, `config/llm/`, `dev/__init__.py`, `dev/eval/` (no `dev/catalog_build`).
- `catalog/`: five CSV, prebuilt `catalog.db` (from current `data/db/`), `taxonomy.sha256`, optional copy of `docs/1sm_price.xlsx`.
- `dataset/dataset_v1.csv` after freeze (or draft path flagged in meta if not frozen yet).
- `bundle_meta.json` (git HEAD + dirty, hashes).
- Does **not** touch `results/`.
- Preflight: DB counts = CSV; taxonomy hash matches.

Notebook `dev/colab_eval/eval_colab.ipynb` (outputs cleared):

1. Mount Drive; `ROOT = /content/drive/MyDrive/catalog_agent`; `sys.path` ← `ROOT/src`, `ROOT`.
2. Install **only missing** imports (check first): expect `rapidfuzz`, `pydantic-settings`; do **not** `pip install` fastapi/alembic/openpyxl/ruff/pytest/uv.
3. Load Colab secrets `OPENAI_API_KEY`, `NVIDIA_API_KEY`, `GEMINI_API_KEY` (never print).
4. Probe cell: list models + tiny tool-call smoke; providers as a Python list the user can comment out.
5. Run cell → `dev.eval` runner with resume.
6. Score/report cell → machine + human tables + summary.

All notebook paths under `MyDrive/catalog_agent`.

### 5. Ignores + docs

- `.gitignore` + `.cursorindexingignore`: `dev/colab_eval/catalog_agent/` (generated). Ensure `data/eval/work/`, `data/eval/results/` already ignored (they are).
- `manuals/eval_colab.md` (Russian): copy folder to Drive, secrets, probe, run, resume, how to pull results back.
- Link from `manuals/index.md` + `README.md`.
- Add `dev/colab_eval/` to «Структура проекта» in `manuals/architecture.md`.

### 6. Dataset handoff (with user)

1. Copy draft → work file; `fill-oracle` (should match prefilled SKUs).
2. `validate` against real DB + CSV oracle.
3. `review-sheet` → user reviews.
4. On user ✅: `freeze` → tracked `data/eval/dataset/v1/`.

If validate fails on a draft row → stop and report; do not silently change gold labels (Planner/user fix).

### 7. Handoff

- `scripts/dev/check.sh` green for new `dev/eval` code (mypy may need path inclusion if not already covering `dev/`).
- Append `READY_FOR_TEST` to `agent_docs/progress/stage_4.md`.
- Note: Colab live run is user-driven after TEST_PASS of offline suite.

## Acceptance (coder-side)

- Oracle + validate pass on the draft (or a fixed draft after review).
- Bundle builds without openpyxl/alembic imports from Colab modules.
- Resume: second `run` skips done cases; no truncation of `turns.jsonl`.
- Mutation helpers exist for @Tester (or pure functions in `score.py`).
- No agent/prompt/config behaviour change; no `src/catalog/lookup.py` yet.
