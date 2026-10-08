# Test report — Stage 0, part B

Date: 2026-10-08 · Instruction: `agent_docs/instructions/tester_0.md` · Verdict: **PASS**

Written by the main agent in the tester role (the @Tester subagent failed to start: `resource_exhausted`, user chose to continue in chat).

## Files

- `tests/integration/catalog_testlib.py` — helpers: migrated / imported tmp SQLite DB via the alembic API, CSV oracle (`oracle`, `attribute_columns`, `oracle_value`), CSV copy writer. Separate module name so it does not clash with `tests/hooks/conftest.py` (`from conftest import …`).
- `tests/integration/conftest.py` — session fixtures `engine` (full import of the real CSV), `session`, `tax_dir`, `tax`.
- `tests/integration/test_db_schema.py` — DB-1…DB-5.
- `tests/integration/test_db_import.py` — IMP-1…IMP-10.
- `tests/integration/test_taxonomy.py` — TAX-1…TAX-6.
- `tests/unit/test_taxonomy_validator.py` — VAL-1…VAL-7.
- `tests/integration/test_catalog_search.py` — SRCH-* (14 scenarios incl. anchors and the empty case) + SRCH-count + applies_when.

## Results

| IDs | Result | Notes |
|---|---|---|
| DB-1…DB-5 | pass | `alembic check` clean; downgrade/upgrade; FK pragma; 3 check constraints |
| IMP-1…IMP-10 | pass | 999 rows; value counts = non-empty cells; 20-row samples per category; llm origins cpu 48 / gpu 44 / motherboard 1 / storage 3; re-import no-op; keep / mark-deleted / restore; 5 contract errors roll back (incl. an earlier price change in the same file); no-migration hint; price update touches one row |
| TAX-1…TAX-6 | pass | byte-identical + hash; agent vs card attributes; every count = `count_products`; JSON ints; value sets = CSV; all 999 products reachable; deleted product excluded |
| VAL-1…VAL-7 | pass | all five reasons; case/whitespace normalisation; several errors; never raises |
| SRCH-* | pass | all scenarios match the CSV oracle; anchors 068336, 117290, 112313, 104924, 104260, 092415 found; sorting price → source_id; `limit=3` |

Scenario replacements: none (every non-empty scenario is non-empty on the real data).

## Commands

| Command | Exit |
|---|---|
| `uv run --locked pytest tests -q` | 0 (247 passed) |
| `scripts/dev/check.sh` (ruff, mypy, bandit, tests) | 0 |

## Defects

None in the code under test. One environment fix was made by the parent before testing (logged in progress): `src/core/settings.py` reads `.env` only when readable — the agent sandbox masks `.env`, which crashed every CLI call without `--db-url`.
