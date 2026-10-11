# Tester instructions — Stage 4 (eval)

Status: **INSTRUCTIONS_READY** (2026-10-11). Plan → `agent_docs/plans/stage_4.md`. Contract → `eval_dataset`. Coder → `coder_4.md`. Start when progress has `READY_FOR_TEST`.
Run mode: offline sandbox. Live Colab runs are **user HITL** (not pytest live on this host). No Auto-review required for offline gates.

## Scope

Own `tests/` only. Prove: SQL oracle, dataset gate, filter canonicalisation, scorer + mutation check, resume behaviour, harness use of `catalog.lookup`, bundle preflight (no real LLM required — FakeLLM / recorded turns OK). Lookup unit coverage already in `test_catalog_lookup.py` (T1) — do not re-test the whole lookup module here.

Do **not** edit `src/`, `dev/` (except reading), or gold labels in the dataset to make tests pass — report FAIL.

## Test map

### Unit (`tests/unit/`)

| Id | Check |
|---|---|
| T4-U1 | Oracle: `source_id` TEXT with leading zeros; rejects multi-statement / DML SQL |
| T4-U2 | Canonical filters: `$in` singleton ≡ `$eq`; `$in` set equality; float numbers |
| T4-U3 | Scorer: status / classifier / filters / gp / set / delivered rules from contract |
| T4-U4 | Mutation operators flip the matching check; unmutated fixture passes |
| T4-U5 | Resume logic: done case skipped; `run_error` case retried; overwrite of `turns.jsonl` forbidden (append only) |

### Integration (`tests/integration/`)

| Id | Check |
|---|---|
| T4-I1 | Gate on real CSV + imported DB: for every **search** row in the draft (or frozen v1), executor `source_id` set == SQL set |
| T4-I2 | Count bands: results ≤10, too_many 11…25, empty 0 on the draft |
| T4-I3 | Runner/scorer wiring: after a FakeLLM search turn, `catalog.lookup.skus_by_ids` on delivered / matched ids equals CSV `source_id` (smoke; full lookup tests = T1) |
| T4-I4 | Bundle preflight (or builder dry-run): DB counts = CSV; taxonomy hash; Colab import graph of `dev/eval` modules does not import `dev.catalog_build` / `openpyxl` / `alembic` / `fastapi` |
| T4-I5 | End-to-end smoke: FakeLLM scripted tool sequence for one `results` and one `too_many` case → `turns.jsonl` + `score` → expected pass/fail |

### Out of pytest (user / report)

| Id | Check |
|---|---|
| T4-H1 | After Colab: for each provider folder, `machine.csv` + `human.csv` + `summary.md` exist; no silent overwrite of older attempts |
| T4-H2 | Baseline report `agent_docs/reports/eval_s4_baseline.md`: snapshot id, metrics, disagreements list |

## Commands

```bash
source scripts/dev/env.sh
scripts/dev/check.sh
# or focused:
uv run --locked pytest tests/unit/test_eval_*.py tests/integration/test_eval_*.py -q
```

No `tests/live/` requirement for S4 on this host (providers blocked). Optional local `python -m dev.eval run` only if the user provides keys.

## Dataset

Gold source: `agent_docs/drafts/eval_dataset_v1_draft.csv` until freeze; then `data/eval/dataset/v1/dataset_v1.csv`. If gate fails on a row → `TEST_FAIL` with case ids; do not rewrite gold.

## Report

Write `agent_docs/reports/test_4.md` (expected vs actual, coder actions). Append `TEST_PASS` / `TEST_FAIL` / `BLOCKED` to `agent_docs/progress/stage_4.md`.

After user Colab runs land under `data/eval/results/`, write `eval_s4_baseline.md` (T4-H2) and append a progress line.

## Acceptance

- Offline suite green; mutation check fails as designed.
- Gate green on frozen (or draft) dataset.
- Bundle smoke without full project install surface.
- Clear note that SKUs come from `catalog.lookup` (T1 done); no duplicate `dev/eval/idmap.py`.
