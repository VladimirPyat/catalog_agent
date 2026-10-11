"""[T4-I1][T4-I2] Dataset gate + count bands on draft CSV vs imported DB / SQL oracle."""

from __future__ import annotations

from pathlib import Path

import pytest

from catalog.tools import ToolContext
from core.settings import PROJECT_ROOT
from dev.eval.dataset import DEFAULT_DRAFT, load_dataset, validate_dataset
from dev.eval.oracle import load_oracle, run_sql

DRAFT = PROJECT_ROOT / "agent_docs" / "drafts" / "eval_dataset_v1_draft.csv"
WORK = PROJECT_ROOT / "data" / "eval" / "work" / "dataset_v1_work.csv"
MAX_RESULTS = 10
MAX_TOO_MANY = 25


def _gold_csv() -> Path:
    frozen = PROJECT_ROOT / "data" / "eval" / "dataset" / "v1" / "dataset_v1.csv"
    if frozen.is_file():
        return frozen
    if WORK.is_file():
        return WORK
    return DRAFT if DRAFT.is_file() else DEFAULT_DRAFT


@pytest.fixture(scope="module")
def gold_rows():
    path = _gold_csv()
    assert path.is_file(), f"missing gold dataset: {path}"
    return load_dataset(path)


def test_t4_i1_gate_executor_skus_match_sql(ctx: ToolContext, gold_rows) -> None:
    """[T4-I1] for every search row, executor source_id set == SQL set."""
    issues = validate_dataset(gold_rows, ctx)
    fail_ids = sorted({f"{i.case_id}/t{i.turn}" for i in issues})
    assert not issues, f"gate failed on {fail_ids}: {[i.message for i in issues[:12]]}"


def test_t4_i2_count_bands_on_draft(gold_rows) -> None:
    """[T4-I2] results 1..10, too_many 11..25, empty 0 (SQL counts)."""
    search = [r for r in gold_rows if r.is_search()]
    assert search, "no search turns in gold dataset"
    conn = load_oracle()
    bad: list[str] = []
    try:
        for row in search:
            label = f"{row.case_id}/t{row.turn}"
            sql_count = run_sql(conn, row.exp_sql).count
            status, reason = row.exp_status, row.exp_reason
            if status == "results":
                if not (1 <= sql_count <= MAX_RESULTS):
                    bad.append(f"{label}: results count={sql_count}")
            elif status == "clarify" and reason == "too_many":
                if not (MAX_RESULTS < sql_count <= MAX_TOO_MANY):
                    bad.append(f"{label}: too_many count={sql_count}")
            elif status == "clarify" and reason == "empty":
                if sql_count != 0:
                    bad.append(f"{label}: empty count={sql_count}")
    finally:
        conn.close()
    assert not bad, f"count band failures: {bad}"
