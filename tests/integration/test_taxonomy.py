"""Таксономия по реальной БД: детерминизм, состав, счётчики, достижимость каждого товара."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest
from catalog_testlib import (
    CSV_DIR,
    EXPECTED_ROWS,
    SLUGS,
    attribute_columns,
    category_yaml,
    csv_rows,
    imported_engine,
    oracle_value,
    read_header,
    write_rows,
)
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from catalog.query import count_products, find_products
from catalog.taxonomy import Taxonomy, load_taxonomy, validate_filters
from dev.catalog_build.importer import run_import
from dev.catalog_build.taxonomy_build import build_taxonomy, write_taxonomy

PRICE = "price"
# Independent of `catalog.equivalents` (user decision 2026-10-11): only storage.capacity is widened.
STORAGE_CAPACITY = ("storage", "capacity")
_PAIRS = ((250.0, 256.0), (500.0, 512.0), (1000.0, 1024.0), (2000.0, 2048.0), (4000.0, 4096.0))
STORAGE_CAPACITY_PARTNER = dict(_PAIRS) | {b: a for a, b in _PAIRS}


def test_deterministic_with_hash(engine: Engine, tax_dir: Path, tmp_path: Path) -> None:
    """[TAX-1]"""
    with Session(engine) as s:
        write_taxonomy(build_taxonomy(s), tmp_path)
    first = (tax_dir / "taxonomy.json").read_bytes()
    assert (tmp_path / "taxonomy.json").read_bytes() == first
    assert (tax_dir / "taxonomy.sha256").read_text(encoding="utf-8") == hashlib.sha256(first).hexdigest() + "\n"
    load_taxonomy(tax_dir / "taxonomy.json")


@pytest.mark.parametrize("slug", SLUGS)
def test_agent_and_card_attributes(tax: Taxonomy, slug: str) -> None:
    """[TAX-2] агентские ключи в порядке YAML + `price` последним (S1)."""
    cfg = category_yaml(slug)["attributes"]
    cat = tax.category(slug)
    assert cat is not None
    assert [a.key for a in cat.attributes] == [a["key"] for a in cfg if a["agent_filterable"]] + [PRICE]
    assert [a.key for a in cat.card_attributes] == [a["key"] for a in cfg if not a["agent_filterable"]]
    assert cat.product_count == EXPECTED_ROWS[slug]


@pytest.mark.parametrize("slug", SLUGS)
def test_counts_sorting_and_range(tax: Taxonomy, session: Session, slug: str) -> None:
    """[TAX-3] `price` без `values` пропускается (диапазон цены — [FLT-2])."""
    cat = tax.category(slug)
    assert cat is not None
    for attr in cat.attributes:
        if attr.key == PRICE:
            continue
        for item in attr.values:
            check = validate_filters(tax, slug, {attr.key: {"$eq": item.value}})
            assert check.ok and check.filters is not None, check.errors
            expected = item.count
            partner = STORAGE_CAPACITY_PARTNER.get(float(item.value)) if (slug, attr.key) == STORAGE_CAPACITY else None
            if partner is not None:
                # [S4-TICKET/capacity-tolerance] `$eq` also matches the hand-listed decimal/binary partner.
                expected += sum(v.count for v in attr.values if float(v.value) == partner)
            assert count_products(session, slug, check.filters) == expected, (attr.key, item.value)
        if attr.type == "num":
            nums = [float(v.value) for v in attr.values]
            assert nums == sorted(nums)
            assert attr.range is not None
            assert (attr.range.min, attr.range.max) == (attr.values[0].value, attr.values[-1].value)
        else:
            keys = [(-v.count, str(v.value).lower() if isinstance(v.value, bool) else v.value) for v in attr.values]
            assert keys == sorted(keys)


def test_integer_numbers_are_json_ints(tax_dir: Path) -> None:
    """[TAX-3] целые числа записаны без `.0`."""
    data = json.loads((tax_dir / "taxonomy.json").read_text(encoding="utf-8"))
    for cat in data["categories"]:
        for attr in cat["attributes"]:
            if attr["type"] != "num":
                continue
            for item in attr["values"]:
                value = item["value"]
                if float(value).is_integer():
                    assert isinstance(value, int), (cat["slug"], attr["key"], value)


@pytest.mark.parametrize("slug", SLUGS)
def test_values_match_csv(tax: Taxonomy, slug: str) -> None:
    """[TAX-4] множества значений = различные непустые ячейки CSV (`price` — не столбец атрибута)."""
    cat = tax.category(slug)
    assert cat is not None
    rows = csv_rows(slug)
    by_key = {a["key"]: (a, col) for a, col in attribute_columns(slug)}
    for attr in cat.attributes:
        if attr.key == PRICE:
            continue
        cfg, col = by_key[attr.key]
        expected = {oracle_value(cfg["type"], r[col]) for r in rows if r[col] != ""}
        got = {float(v.value) if attr.type == "num" else v.value for v in attr.values}
        assert got == expected, attr.key


def _row_filters(slug: str, row: dict[str, str]) -> dict[str, Any]:
    return {
        a["key"]: {"$eq": oracle_value(a["type"], row[col])}
        for a, col in attribute_columns(slug)
        if a["agent_filterable"] and row[col] != ""
    }


@pytest.mark.parametrize("slug", SLUGS)
def test_every_product_reachable(tax: Taxonomy, session: Session, slug: str) -> None:
    """[TAX-5] фильтр из всех agent-значений товара находит этот товар."""
    for row in csv_rows(slug):
        check = validate_filters(tax, slug, _row_filters(slug, row))
        assert check.ok and check.filters, (row["source_id"], check.errors)
        found = {p.source_id for p in find_products(session, slug, check.filters)}
        assert row["source_id"] in found


def test_deleted_products_excluded(tax: Taxonomy, tmp_path: Path) -> None:
    """[TAX-6]"""
    engine = imported_engine(tmp_path / "db.sqlite3")
    rows = csv_rows("gpu")
    gone = rows[0]
    csv_dir = tmp_path / "csv"
    write_rows(csv_dir / "gpu.csv", read_header(CSV_DIR / "gpu.csv"), [r for r in rows if r is not gone])
    run_import(engine, csv_dir, ["gpu"], missing="mark-deleted")
    with Session(engine) as s:
        write_taxonomy(build_taxonomy(s), tmp_path / "tax")
    reduced = load_taxonomy(tmp_path / "tax" / "taxonomy.json")
    full_cat, cat = tax.category("gpu"), reduced.category("gpu")
    assert full_cat is not None and cat is not None
    assert cat.product_count == full_cat.product_count - 1
    removed = {k: v["$eq"] for k, v in _row_filters("gpu", gone).items()}
    for attr, full_attr in zip(cat.attributes, full_cat.attributes, strict=True):
        before = {v.value: v.count for v in full_attr.values}
        after = {v.value: v.count for v in attr.values}
        for value, count in before.items():
            expected = count - 1 if removed.get(attr.key) == value else count
            assert after.get(value, 0) == expected, (attr.key, value)
    engine.dispose()
