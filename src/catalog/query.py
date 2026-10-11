"""Поиск товаров по уже проверенным фильтрам (`validate_filters`) поверх EAV-значений.

Ключ `price` — псевдофильтр по столбцу `products.price` (только `$gte` / `$lte`);
остальные ключи — атрибуты категории в `product_attributes`.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from decimal import Decimal
from typing import Any

from sqlalchemy import ColumnElement, Select, and_, case, exists, func, literal, select
from sqlalchemy.orm import Session

from catalog.equivalents import equivalent_numbers
from catalog.taxonomy import TaxAttribute
from db.orm import Attribute, Category, Product, ProductAttribute

PRICE_KEY = "price"
NUM_OPS = frozenset({"$eq", "$in", "$gte", "$lte"})
SCALAR_OPS = frozenset({"$eq", "$in"})
PRICE_OPS = frozenset({"$gte", "$lte"})
DEFAULT_AVAILABILITY_ORDER = ("in_stock", "on_order", "out_of_stock")

Filters = Mapping[str, Mapping[str, Any]]
JsonScalar = bool | int | float | str


def _is_number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _as_str(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def json_number(value: float) -> int | float:
    """Число для JSON: целое без `.0`."""
    return int(value) if float(value).is_integer() else float(value)


def json_price(value: Decimal | float) -> int | float:
    """Цена для JSON: целое без `.0`, иначе float с двумя знаками."""
    amount = Decimal(str(value))
    return int(amount) if amount == amount.to_integral_value() else round(float(amount), 2)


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


def _widen(category: str, key: str, op: str, value: Any) -> tuple[str, Any]:
    """`$eq` / `$in` по числу расширяются равнозначными значениями (`catalog.equivalents`)."""
    if op not in SCALAR_OPS:
        return op, value
    items = value if op == "$in" and isinstance(value, Sequence) and not isinstance(value, str) else [value]
    if not all(_is_number(v) for v in items):
        return op, value
    widened = list(dict.fromkeys(n for v in items for n in equivalent_numbers(category, key, v)))
    if len(widened) == len(items):
        return op, value
    return "$in", widened


def _price_condition(op: str, value: Any) -> ColumnElement[bool]:
    bound = Decimal(str(value))
    if op == "$gte":
        return Product.price >= bound
    if op == "$lte":
        return Product.price <= bound
    raise ValueError(f"unsupported op {op!r} for {PRICE_KEY}")


def _filtered[*Ts](stmt: Select[*Ts], category: str, filters: Filters) -> Select[*Ts]:
    """Добавляет к SELECT по `products` категорию, неудалённость и условия фильтров."""
    stmt = stmt.join(Category, Product.category_id == Category.id).where(
        Category.slug == category, Product.is_deleted.is_(False)
    )
    for key, ops in filters.items():
        if key == PRICE_KEY:
            stmt = stmt.where(*[_price_condition(op, value) for op, value in ops.items()])
            continue
        conditions = [_op_condition(*_widen(category, key, op, value)) for op, value in ops.items()]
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
    return stmt


def build_query(category: str, filters: Filters) -> Select[Product]:
    """SELECT товаров категории (без удалённых) по фильтрам; порядок — цена, затем `source_id`."""
    return _filtered(select(Product), category, filters).order_by(Product.price.asc(), Product.source_id.asc())


def _check_filters(session: Session, category: str, filters: Filters) -> None:
    """Ключи и операции сверяются с типами из строк `attributes`; несоответствие — `ValueError`."""
    attr_keys = [key for key in filters if key != PRICE_KEY]
    rows = (
        session.execute(
            select(Attribute.key, Attribute.type)
            .join(Category, Attribute.category_id == Category.id)
            .where(Category.slug == category, Attribute.key.in_(attr_keys))
        ).all()
        if attr_keys
        else []
    )
    types = {key: kind for key, kind in rows}
    for key, ops in filters.items():
        if key == PRICE_KEY:
            for op, value in ops.items():
                if op not in PRICE_OPS:
                    raise ValueError(f"{key}: op {op!r} is not valid for the price filter")
                if not _is_number(value):
                    raise ValueError(f"{key}: expected a number, got {value!r}")
            continue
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
    filters: Filters,
    *,
    limit: int | None = None,
) -> list[Product]:
    """Товары категории по проверенным фильтрам, от дешёвых к дорогим."""
    _check_filters(session, category, filters)
    stmt = build_query(category, filters)
    if limit is not None:
        stmt = stmt.limit(limit)
    return list(session.scalars(stmt))


def count_products(session: Session, category: str, filters: Filters) -> int:
    """Число товаров категории по проверенным фильтрам."""
    _check_filters(session, category, filters)
    sub = _filtered(select(Product.id), category, filters).subquery()
    return int(session.scalar(select(func.count()).select_from(sub)) or 0)


def _value_sort_key(item: tuple[JsonScalar, int]) -> tuple[int, str]:
    value, count = item
    return -count, str(value).lower() if isinstance(value, bool) else str(value)


def count_values(
    session: Session, category: str, filters: Filters, key: str, kind: str
) -> list[tuple[JsonScalar, int]]:
    """Значения атрибута `key` типа `kind` с числом товаров среди товаров, подходящих под фильтры.

    `num` — по возрастанию значения; `bool` — `True` / `False`; остальные — по убыванию числа
    товаров, затем по значению.
    """
    _check_filters(session, category, filters)
    subset = _filtered(select(Product.id), category, filters).subquery()
    column: Any = ProductAttribute.value_num if kind == "num" else ProductAttribute.value_str
    category_id = select(Category.id).where(Category.slug == category).scalar_subquery()
    rows = session.execute(
        select(column, func.count())
        .join(Attribute, ProductAttribute.attribute_id == Attribute.id)
        .where(
            Attribute.category_id == category_id,
            Attribute.key == key,
            ProductAttribute.product_id.in_(select(subset.c.id)),
        )
        .group_by(column)
    ).all()
    if kind == "num":
        nums = sorted((float(v), int(c)) for v, c in rows if v is not None)
        return [(json_number(v), c) for v, c in nums]
    items: list[tuple[JsonScalar, int]]
    if kind == "bool":
        items = [(v == "true", int(c)) for v, c in rows if v is not None]
    else:
        items = [(str(v), int(c)) for v, c in rows if v is not None]
    items.sort(key=_value_sort_key)
    return items


def value_counts(
    session: Session, category: str, filters: Filters, attr: TaxAttribute
) -> list[tuple[JsonScalar, int]]:
    """Значения атрибута таксономии с числом товаров внутри подмножества по фильтрам."""
    return count_values(session, category, filters, attr.key, attr.type)


def price_range(session: Session, category: str, filters: Filters) -> tuple[int | float, int | float] | None:
    """Минимальная и максимальная цена товаров по фильтрам; `None`, если товаров нет."""
    _check_filters(session, category, filters)
    row = session.execute(
        _filtered(select(func.min(Product.price), func.max(Product.price)), category, filters)
    ).one()
    low, high = row
    if low is None or high is None:
        return None
    return json_price(low), json_price(high)


def find_product_ids(
    session: Session,
    category: str,
    filters: Filters,
    *,
    availability_order: Sequence[str] = DEFAULT_AVAILABILITY_ORDER,
    limit: int | None = None,
) -> tuple[int, list[int]]:
    """Число товаров по фильтрам и их id: сначала по рангу наличия, затем по цене, затем по id."""
    total = count_products(session, category, filters)
    ranks = {code: i for i, code in enumerate(availability_order)}
    rank: Any = case(ranks, value=Product.availability, else_=len(ranks)) if ranks else literal(0)
    stmt = _filtered(select(Product.id), category, filters).order_by(rank, Product.price.asc(), Product.id.asc())
    if limit is not None:
        stmt = stmt.limit(limit)
    return total, [int(i) for i in session.scalars(stmt)]
