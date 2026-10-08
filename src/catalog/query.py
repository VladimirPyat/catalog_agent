"""Поиск товаров по уже проверенным фильтрам (`validate_filters`) поверх EAV-значений.

Без статусов, вариантов и ослабления фильтров — это инструменты S1.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from sqlalchemy import ColumnElement, Select, and_, exists, func, select
from sqlalchemy.orm import Session

from db.orm import Attribute, Category, Product, ProductAttribute

NUM_OPS = frozenset({"$eq", "$in", "$gte", "$lte"})
SCALAR_OPS = frozenset({"$eq", "$in"})


def _is_number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _as_str(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _op_condition(op: str, value: Any) -> ColumnElement[bool]:
    """Условие на `product_attributes` для одной операции.

    Столбец выбирается по типу значения из проверенных фильтров: числа (тип `num`) —
    `value_num`, строки и bool (`enum`/`str`/`bool`) — `value_str`.
    """
    sample = value[0] if op == "$in" and isinstance(value, Sequence) and value else value
    if _is_number(sample):
        column: Any = ProductAttribute.value_num
        if op == "$eq":
            return column == float(value)
        if op == "$in":
            return column.in_([float(v) for v in value])
        if op == "$gte":
            return column >= float(value)
        if op == "$lte":
            return column <= float(value)
    else:
        column = ProductAttribute.value_str
        if op == "$eq":
            return column == _as_str(value)
        if op == "$in":
            return column.in_([_as_str(v) for v in value])
    raise ValueError(f"unsupported op {op!r} for value {value!r}")


def build_query(category: str, filters: Mapping[str, Mapping[str, Any]]) -> Select[Product]:
    """SELECT товаров категории (без удалённых) по фильтрам; порядок — цена, затем `source_id`."""
    stmt = (
        select(Product)
        .join(Category, Product.category_id == Category.id)
        .where(Category.slug == category, Product.is_deleted.is_(False))
    )
    for key, ops in filters.items():
        conditions = [_op_condition(op, value) for op, value in ops.items()]
        stmt = stmt.where(
            exists()
            .where(
                ProductAttribute.product_id == Product.id,
                ProductAttribute.attribute_id == Attribute.id,
                Attribute.category_id == Product.category_id,
                Attribute.key == key,
                and_(*conditions),
            )
            .correlate(Product)
        )
    return stmt.order_by(Product.price.asc(), Product.source_id.asc())


def _check_filters(session: Session, category: str, filters: Mapping[str, Mapping[str, Any]]) -> None:
    """Ключи и операции сверяются с типами из строк `attributes`; несоответствие — `ValueError`."""
    if not filters:
        return
    rows = session.execute(
        select(Attribute.key, Attribute.type)
        .join(Category, Attribute.category_id == Category.id)
        .where(Category.slug == category, Attribute.key.in_(list(filters)))
    ).all()
    types = {key: kind for key, kind in rows}
    for key, ops in filters.items():
        kind = types.get(key)
        if kind is None:
            raise ValueError(f"unknown attribute {key!r} for category {category!r}")
        allowed = NUM_OPS if kind == "num" else SCALAR_OPS
        for op, value in ops.items():
            if op not in allowed:
                raise ValueError(f"{key}: op {op!r} is not valid for type {kind!r}")
            items = value if op == "$in" else [value]
            if kind == "num" and not all(_is_number(v) for v in items):
                raise ValueError(f"{key}: expected numbers, got {value!r}")
            if kind != "num" and any(_is_number(v) for v in items):
                raise ValueError(f"{key}: expected text/bool, got {value!r}")


def find_products(
    session: Session,
    category: str,
    filters: Mapping[str, Mapping[str, Any]],
    *,
    limit: int | None = None,
) -> list[Product]:
    """Товары категории по проверенным фильтрам, от дешёвых к дорогим."""
    _check_filters(session, category, filters)
    stmt = build_query(category, filters)
    if limit is not None:
        stmt = stmt.limit(limit)
    return list(session.scalars(stmt))


def count_products(session: Session, category: str, filters: Mapping[str, Mapping[str, Any]]) -> int:
    """Число товаров категории по проверенным фильтрам."""
    _check_filters(session, category, filters)
    sub = build_query(category, filters).order_by(None).subquery()
    return int(session.scalar(select(func.count()).select_from(sub)) or 0)
