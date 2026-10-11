"""Не-tool lookups: `skus_by_ids` / `products_by_ids` на реальной импортированной БД."""

from __future__ import annotations

from typing import Any

import pytest
from catalog_testlib import (
    EXPECTED_ROWS,
    SLUGS,
    attribute_columns,
    csv_rows,
    db_ids,
    oracle,
    oracle_value,
)
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from catalog.lookup import products_by_ids, skus_by_ids
from catalog.tools import ToolContext, run_tool
from db.orm import Product

GPU_FILTER = {"gpu_model": {"$eq": "RTX 5060 Ti"}, "brand": {"$eq": "MSI"}}
GPU_ANCHOR = "117290"
UNKNOWN_ID = 10**9


@pytest.fixture(scope="module")
def ids_map(engine: Engine) -> dict[str, int]:
    return db_ids(engine)


@pytest.fixture(scope="module")
def id_to_sku(ids_map: dict[str, int]) -> dict[int, str]:
    return {pid: sku for sku, pid in ids_map.items()}


def _csv_by_source(slug: str) -> dict[str, dict[str, str]]:
    return {row["source_id"]: row for row in csv_rows(slug)}


def _expected_attributes(slug: str, row: dict[str, str]) -> dict[str, Any]:
    attrs: dict[str, Any] = {}
    for attr, column in attribute_columns(slug):
        cell = row[column]
        if cell == "":
            continue
        attrs[attr["key"]] = oracle_value(attr["type"], cell)
    return attrs


def test_skus_match_get_products_and_csv(
    ctx: ToolContext, session: Session, ids_map: dict[str, int], id_to_sku: dict[int, str]
) -> None:
    """[LOOKUP-1] ids из get_products (MSI RTX 5060 Ti) → SKU = source_id тех же строк CSV; якорь 117290."""
    result = run_tool("get_products", {"category": "gpu", "filters": GPU_FILTER}, ctx)
    assert result["status"] == "found", result
    ids: list[int] = result["ids"]
    assert ids

    expected_skus = oracle("gpu", lambda v: v["gpu_model"] == "RTX 5060 Ti" and v["brand"] == "MSI")
    assert GPU_ANCHOR in expected_skus
    assert set(ids) == {ids_map[sku] for sku in expected_skus}

    skus = skus_by_ids(session, ids)
    assert skus == [id_to_sku[product_id] for product_id in ids]
    assert set(skus) == expected_skus
    assert GPU_ANCHOR in skus
    for sku in skus:
        assert _csv_by_source("gpu")[sku]["brand"] == "MSI"
        assert _csv_by_source("gpu")[sku]["gpu_model"] == "RTX 5060 Ti"


def test_order_duplicates_and_empty(
    session: Session, ids_map: dict[str, int], id_to_sku: dict[int, str]
) -> None:
    """[LOOKUP-2] порядок и дубликаты сохраняются; пустой список → [] без ошибки."""
    assert skus_by_ids(session, []) == []
    assert products_by_ids(session, []) == []

    a = ids_map[csv_rows("cpu")[0]["source_id"]]
    b = ids_map[csv_rows("gpu")[0]["source_id"]]
    c = ids_map[csv_rows("ram")[0]["source_id"]]
    ordered = [b, a, c, a, b]

    assert skus_by_ids(session, ordered) == [id_to_sku[i] for i in ordered]
    products = products_by_ids(session, ordered)
    assert [p["id"] for p in products] == ordered
    assert [p["source_id"] for p in products] == [id_to_sku[i] for i in ordered]


def test_unknown_id_raises(session: Session, ids_map: dict[str, int]) -> None:
    """[LOOKUP-3a] неизвестный id → LookupError с этим id."""
    known = ids_map[csv_rows("cpu")[0]["source_id"]]
    assert UNKNOWN_ID not in ids_map.values()
    with pytest.raises(LookupError) as exc:
        skus_by_ids(session, [known, UNKNOWN_ID])
    assert str(UNKNOWN_ID) in str(exc.value)

    with pytest.raises(LookupError) as exc:
        products_by_ids(session, [UNKNOWN_ID])
    assert str(UNKNOWN_ID) in str(exc.value)


def test_soft_deleted_raises(session: Session, ids_map: dict[str, int]) -> None:
    """[LOOKUP-3b] soft-deleted product → LookupError с этим id."""
    product_id = ids_map[csv_rows("gpu")[0]["source_id"]]
    product = session.get(Product, product_id)
    assert product is not None and product.is_deleted is False
    product.is_deleted = True
    session.flush()
    try:
        with pytest.raises(LookupError) as exc:
            skus_by_ids(session, [product_id])
        assert str(product_id) in str(exc.value)
        with pytest.raises(LookupError) as exc:
            products_by_ids(session, [product_id])
        assert str(product_id) in str(exc.value)
    finally:
        session.rollback()


@pytest.mark.parametrize("slug", SLUGS)
def test_products_by_ids_match_csv(session: Session, ids_map: dict[str, int], slug: str) -> None:
    """[LOOKUP-4] одна позиция на категорию: поля и атрибуты = CSV (num как float)."""
    row = csv_rows(slug)[0]
    product_id = ids_map[row["source_id"]]
    [got] = products_by_ids(session, [product_id])

    assert list(got) == [
        "id",
        "source_id",
        "category",
        "name",
        "model_code",
        "price",
        "availability",
        "attributes",
    ]
    assert got["id"] == product_id
    assert got["source_id"] == row["source_id"]
    assert got["category"] == slug
    assert got["name"] == row["name"]
    assert got["model_code"] == (row["model_code"] or None)
    assert got["price"] == row["price"]
    assert isinstance(got["price"], str)
    assert got["availability"] == row["availability"]
    assert got["attributes"] == _expected_attributes(slug, row)


def test_large_storage_ids_one_call(session: Session, ids_map: dict[str, int]) -> None:
    """[LOOKUP-5] все id storage (>300) в одном вызове (chunking path)."""
    rows = csv_rows("storage")
    assert len(rows) == EXPECTED_ROWS["storage"] > 300
    ids = [ids_map[row["source_id"]] for row in rows]
    expected_skus = [row["source_id"] for row in rows]

    assert skus_by_ids(session, ids) == expected_skus
    products = products_by_ids(session, ids)
    assert len(products) == len(ids)
    assert [p["id"] for p in products] == ids
    assert [p["source_id"] for p in products] == expected_skus
    assert all(p["category"] == "storage" for p in products)


def test_large_all_ids_chunk_boundary(session: Session, ids_map: dict[str, int]) -> None:
    """[LOOKUP-5b] все 999 id каталога (>500) — два IN-чанка без потерь порядка."""
    ordered_source: list[str] = []
    for slug in SLUGS:
        ordered_source.extend(row["source_id"] for row in csv_rows(slug))
    assert len(ordered_source) == sum(EXPECTED_ROWS.values()) > 500
    ids = [ids_map[sku] for sku in ordered_source]
    assert skus_by_ids(session, ids) == ordered_source
    # Spot-check products_by_ids does not drop rows across chunks.
    assert len(products_by_ids(session, ids)) == len(ids)


def test_alive_ids_only_from_db(session: Session) -> None:
    """Служебная проверка: в фикстуре нет soft-deleted (LOOKUP-3b откатывается)."""
    deleted = session.scalars(select(Product.id).where(Product.is_deleted.is_(True))).all()
    assert deleted == []
