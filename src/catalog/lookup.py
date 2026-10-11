"""Не-tool поиск товаров по внутренним id: SKU и полные строки для eval / карточек.

Функции не входят в `tool_schemas` и не видны LLM; вызываются кодом (eval, UI).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from db.orm import Product, ProductAttribute

# SQLite binds are limited; keep IN-lists under the common 999-variable ceiling.
_ID_IN_CHUNK = 500


def _missing_ids(ids: Sequence[int], found: dict[int, Product]) -> list[int]:
    """Ids absent from `found` (unknown or soft-deleted), first occurrence order."""
    missing: list[int] = []
    seen: set[int] = set()
    for product_id in ids:
        if product_id in found or product_id in seen:
            continue
        seen.add(product_id)
        missing.append(product_id)
    return missing


def _load_products(session: Session, ids: Sequence[int]) -> dict[int, Product]:
    """Load non-deleted products by id (chunked IN), with category and attribute values."""
    unique = list(dict.fromkeys(ids))
    by_id: dict[int, Product] = {}
    for start in range(0, len(unique), _ID_IN_CHUNK):
        chunk = unique[start : start + _ID_IN_CHUNK]
        stmt = (
            select(Product)
            .where(Product.id.in_(chunk), Product.is_deleted.is_(False))
            .options(
                selectinload(Product.category),
                selectinload(Product.values).selectinload(ProductAttribute.attribute),
            )
        )
        for product in session.scalars(stmt):
            by_id[product.id] = product
    return by_id


def _attribute_value(row: ProductAttribute) -> Any | None:
    """JSON-ready attribute value; `None` means omit (no stored value)."""
    kind = row.attribute.type
    if kind == "num":
        return row.value_num
    if kind == "bool":
        if row.value_str is None:
            return None
        return row.value_str == "true"
    return row.value_str


def _product_row(product: Product) -> dict[str, Any]:
    """One JSON-serialisable product dict (key order fixed for stable reviews)."""
    attributes: dict[str, Any] = {}
    for row in sorted(product.values, key=lambda pa: pa.attribute_id):
        value = _attribute_value(row)
        if value is None:
            continue
        attributes[row.attribute.key] = value
    return {
        "id": product.id,
        "source_id": product.source_id,
        "category": product.category.slug,
        "name": product.name,
        "model_code": product.model_code,
        "price": format(product.price, ".2f"),
        "availability": product.availability,
        "attributes": attributes,
    }


def skus_by_ids(session: Session, ids: Sequence[int]) -> list[str]:
    """Вернуть `source_id` (SKU магазина) по внутренним id в том же порядке.

    Пустой вход — `[]` без запроса. Неизвестный или мягко удалённый id —
    `LookupError` со списком отсутствующих id.
    """
    if not ids:
        return []
    found = _load_products(session, ids)
    missing = _missing_ids(ids, found)
    if missing:
        raise LookupError(f"missing product ids: {missing}")
    return [found[product_id].source_id for product_id in ids]


def products_by_ids(session: Session, ids: Sequence[int]) -> list[dict[str, Any]]:
    """Вернуть полные строки товаров по внутренним id в том же порядке.

    Атрибуты включают и нефильтруемые (`agent_filterable = false`); ключи
    отсортированы по id атрибута. Цена — строка с двумя знаками после запятой.
    Пустой вход — `[]`. Неизвестный или мягко удалённый id — `LookupError`.
    """
    if not ids:
        return []
    found = _load_products(session, ids)
    missing = _missing_ids(ids, found)
    if missing:
        raise LookupError(f"missing product ids: {missing}")
    return [_product_row(found[product_id]) for product_id in ids]
