"""[T4-U1] SQL oracle: TEXT source_id (leading zeros); reject multi-statement / DML."""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from dev.eval.oracle import OracleError, load_oracle, run_sql, validate_sql


def _mini_csv(directory: Path, slug: str, rows: list[dict[str, str]]) -> None:
    path = directory / f"{slug}.csv"
    fieldnames = list(rows[0].keys())
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def test_t4_u1_source_id_preserves_leading_zeros(tmp_path: Path) -> None:
    """[T4-U1] source_id stays TEXT; leading zeros survive load + SELECT."""
    _mini_csv(
        tmp_path,
        "cpu",
        [
            {
                "source_id": "062841",
                "name": "zero-pad",
                "price": "100",
                "brand": "AMD",
                "price_list_date": "2026-10-06",
            },
            {
                "source_id": "116777",
                "name": "plain",
                "price": "200",
                "brand": "Intel",
                "price_list_date": "2026-10-06",
            },
        ],
    )
    for slug in ("gpu", "motherboard", "ram", "storage"):
        _mini_csv(
            tmp_path,
            slug,
            [
                {
                    "source_id": "1",
                    "name": "x",
                    "price": "1",
                    "brand": "x",
                    "price_list_date": "2026-10-06",
                }
            ],
        )
    conn = load_oracle(tmp_path)
    try:
        result = run_sql(conn, "SELECT source_id FROM cpu WHERE brand='AMD'")
        assert result.skus == ["062841"]
        assert result.count == 1
        # Direct TEXT affinity: numeric coercion must not strip zeros.
        row = conn.execute("SELECT typeof(source_id), source_id FROM cpu WHERE brand='AMD'").fetchone()
        assert row is not None
        assert row[0] == "text"
        assert row[1] == "062841"
    finally:
        conn.close()


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT source_id FROM cpu; SELECT source_id FROM gpu",
        "SELECT source_id FROM cpu; DROP TABLE cpu",
        "DELETE FROM cpu",
        "DROP TABLE cpu",
        "INSERT INTO cpu VALUES (1)",
        "UPDATE cpu SET name='x'",
        "ATTACH DATABASE 'x.db' AS other",
        "PRAGMA table_info(cpu)",
        "SELECT * FROM cpu",
        "SELECT name FROM cpu",
    ],
)
def test_t4_u1_rejects_forbidden_sql(sql: str) -> None:
    """[T4-U1] multi-statement / DML / non-source_id SELECT → OracleError."""
    with pytest.raises(OracleError):
        validate_sql(sql)
