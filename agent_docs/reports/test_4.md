# Test report — Stage 4 (eval harness)

Date: 2026-10-11 · Instructions: `agent_docs/instructions/tester_4.md` · Contract: `eval_dataset` · Verdict: **PASS**

## Scope

Offline pytest for SQL oracle, filter canonicalisation, scorer + mutation check, resume append-only, dataset gate on draft gold, FakeLLM harness smoke via `catalog.lookup` (no duplicate idmap), bundle preflight + import graph. No edits to `src/` / `dev/` / gold labels. T4-H1/H2 (Colab artifacts / baseline report) remain user HITL after live Colab runs.

Gold dataset: `agent_docs/drafts/eval_dataset_v1_draft.csv` (work copy also present; no frozen `data/eval/dataset/v1/` yet).

## Cases

| ID | Result | Notes |
|---|---|---|
| T4-U1 | pass | TEXT `source_id` keeps leading zeros; multi-statement / DML / non-`source_id` SELECT → `OracleError` |
| T4-U2 | pass | `$in` singleton ≡ `$eq`; `$in` set equality; numbers as float (`scoring_form` / `filters_equal`) |
| T4-U3 | pass | status / classifier / filters / gp / set / delivered rules; too_many leaves `delivered_ok` N/A |
| T4-U4 | pass | All mutation kinds flip the mapped check; unmutated fixture `turn_pass` |
| T4-U5 | pass | done skipped / `run_error` retried; `append_turn_record` never truncates `turns.jsonl` |
| T4-I1 | pass | `validate_dataset` on draft: executor SKU set == SQL set for every search turn (0 issues) |
| T4-I2 | pass | Count bands: results 1…10, too_many 11…25, empty 0 (SQL) |
| T4-I3 | pass | `skus_by_ids` on Palit RTX 5070 ids == draft `e014` `exp_skus`; no `dev/eval/idmap.py` |
| T4-I4 | pass | `preflight()` DB counts = CSV + taxonomy hash; `dev/eval` (+ Colab copy) import graph has no `dev.catalog_build` / `openpyxl` / `alembic` / `fastapi` |
| T4-I5 | pass | FakeLLM `e014` (results) + `e031` (too_many) → `turns.jsonl` + `machine.csv` `turn_pass`; resume skips done / retries error / append-only |
| T4-H1 | n/a | User Colab: provider folders must gain `machine.csv` + `human.csv` + `summary.md` |
| T4-H2 | n/a | After Colab: write `agent_docs/reports/eval_s4_baseline.md` |

## Gates

| Command | Exit | Result |
|---|---|---|
| `uv run --locked pytest tests/unit/test_eval_*.py tests/integration/test_eval_*.py -q` | 0 | **27 passed** |
| `scripts/dev/check.sh` | 0 | lint OK; mypy 58 files OK; bandit OK; **523 passed**, 24 deselected (live) |
| `uv run --locked python -m dev.eval validate --dataset agent_docs/drafts/eval_dataset_v1_draft.csv` | 0 | validate OK (53 turns) |

## Defects

None. Gate green on draft — no FAIL case ids.

## Files created

- `tests/unit/test_eval_oracle.py`
- `tests/unit/test_eval_score.py`
- `tests/unit/test_eval_resume.py`
- `tests/integration/test_eval_gate.py`
- `tests/integration/test_eval_harness.py`
- `agent_docs/reports/test_4.md`

## Next

- Stage 4 offline suite → **TEST_PASS**. User reviews `data/eval/work/review_v1.csv` → freeze `data/eval/dataset/v1/`.
- User Colab runs (T4-H1) → @Tester writes `eval_s4_baseline.md` (T4-H2).
- Optional @CodeReviewer on `dev/eval` if desired before freeze.
