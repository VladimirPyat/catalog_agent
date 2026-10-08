"""Сборка каталога на реальном прайсе: эталонные строки, счётчики, покрытие, детерминизм."""

from __future__ import annotations

import csv
from pathlib import Path

import pytest
import yaml

from dev.catalog_build import CATEGORIES_DIR
from dev.catalog_build.__main__ import OutDirs, build
from dev.catalog_build.extract import category_slugs
from dev.catalog_build.prep import BASE_COLUMNS
from dev.catalog_build.schemas import load_category, load_fill

GOLDEN_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "golden"
NON_EMPTY = "<non-empty>"

EXPECTED_ROWS = {"gpu": 105, "cpu": 62, "motherboard": 202, "ram": 283, "storage": 347}
EXCLUDED_IDS = {
    "storage": [
        "112939", "119506", "099841", "121047", "121266", "098132", "122455", "122457",
        "086405", "114049", "114050", "101391", "092516", "111092",
        "117467", "096406", "109175", "109176", "109177", "117466", "115876",
    ],
    "ram": ["117652"],
}
AVAILABILITY = {"in_stock", "out_of_stock", "on_order"}


def _read(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


@pytest.fixture(scope="module")
def out_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("catalog")
    build(OutDirs.from_arg(path))
    return path


@pytest.fixture(scope="module")
def tables(out_dir: Path) -> dict[str, dict[str, dict[str, str]]]:
    return {
        slug: {row["source_id"]: row for row in _read(out_dir / f"{slug}.csv")}
        for slug in EXPECTED_ROWS
    }


def test_categories_match_configs() -> None:
    assert category_slugs() == sorted(EXPECTED_ROWS)


@pytest.mark.parametrize("slug", sorted(EXPECTED_ROWS))
def test_golden_rows(slug: str, tables: dict[str, dict[str, dict[str, str]]]) -> None:
    golden = yaml.safe_load((GOLDEN_DIR / f"{slug}.yaml").read_text(encoding="utf-8"))
    for source_id, expected in golden.items():
        row = tables[slug][source_id]
        for column, value in expected.items():
            if value == NON_EMPTY:
                assert row[column], f"{slug}/{source_id}/{column} is empty"
            else:
                assert row[column] == value, f"{slug}/{source_id}/{column}"


@pytest.mark.parametrize("slug", sorted(EXPECTED_ROWS))
def test_row_counts_and_columns(slug: str, out_dir: Path) -> None:
    rows = _read(out_dir / f"{slug}.csv")
    assert len(rows) == EXPECTED_ROWS[slug]
    cfg = load_category(CATEGORIES_DIR / f"{slug}.yaml")
    assert list(rows[0]) == BASE_COLUMNS + [a.column for a in cfg.attributes]
    ids = [r["source_id"] for r in rows]
    assert ids == sorted(ids)
    assert {r["availability"] for r in rows} <= AVAILABILITY
    assert all(r["category"] == slug and r["price"].count(".") == 1 for r in rows)


def test_excluded_rows(out_dir: Path, tables: dict[str, dict[str, dict[str, str]]]) -> None:
    report = _read(out_dir / "reports" / "prep_report.csv")
    excluded = {r["source_id"] for r in report if r["status"] == "excluded"}
    for slug, ids in EXCLUDED_IDS.items():
        assert not set(ids) & set(tables[slug])
        assert set(ids) <= excluded
    assert len(excluded) == sum(len(v) for v in EXCLUDED_IDS.values())


def test_agent_filterable_fully_covered(out_dir: Path) -> None:
    coverage = _read(out_dir / "reports" / "coverage.csv")
    gaps = [
        f"{r['category']}.{r['key']} {r['filled']}/{r['total']}"
        for r in coverage
        if r["agent_filterable"] == "true" and r["filled"] != r["total"]
    ]
    assert gaps == []


def test_fill_files_load() -> None:
    for slug in EXPECTED_ROWS:
        cfg = load_category(CATEGORIES_DIR / f"{slug}.yaml")
        for entry in load_fill(CATEGORIES_DIR / f"{slug}.fill.yaml"):
            assert cfg.attribute(entry.key) is not None


def test_rerun_is_byte_identical(out_dir: Path, tmp_path: Path) -> None:
    build(OutDirs.from_arg(tmp_path))
    for slug in EXPECTED_ROWS:
        assert (tmp_path / f"{slug}.csv").read_bytes() == (out_dir / f"{slug}.csv").read_bytes()
    for name in ("prep_report.csv", "coverage.csv"):
        assert (tmp_path / "reports" / name).read_bytes() == (
            out_dir / "reports" / name
        ).read_bytes()
