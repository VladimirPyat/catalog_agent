"""Фильтры каталога из БД (контракты `taxonomy` § S1 additions и `tools_api`).

`get_all_filters` — единственное место, где таксономия вычисляется из БД; файл
`taxonomy.json` — лишь снимок этого результата (`python -m dev.catalog_build taxonomy`).
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from catalog.query import PRICE_KEY, count_products, count_values, price_range
from catalog.taxonomy import Taxonomy
from db.orm import Attribute, Category, Product

TAXONOMY_VERSION = 1
NUM_OPS = ["$eq", "$in", "$gte", "$lte"]
SCALAR_OPS = ["$eq", "$in"]
PRICE_OPS = ["$gte", "$lte"]
PRICE_LABEL = "Цена"
PRICE_KEY_ALT = ["цена", "стоимость", "бюджет"]
PRICE_UNIT = "RUB"


class CatalogDataError(Exception):
    """Несогласованные данные каталога в БД (несколько `source`, атрибут с именем `price` и т. п.)."""


def _single(session: Session, column: Any, name: str) -> Any:
    values = session.scalars(select(column).where(Product.is_deleted.is_(False)).distinct()).all()
    if len(values) != 1:
        raise CatalogDataError(f"expected one distinct {name} over products, got {sorted(values)}")
    return values[0]


def _attribute_entry(session: Session, slug: str, attr: Attribute) -> dict[str, Any]:
    values = [{"value": v, "count": c} for v, c in count_values(session, slug, {}, attr.key, attr.type)]
    entry: dict[str, Any] = {
        "key": attr.key,
        "label": attr.label,
        "key_alt": list(attr.key_alt),
        "type": attr.type,
        "unit": attr.unit,
        "applies_when": attr.applies_when,
        "ops": list(NUM_OPS if attr.type == "num" else SCALAR_OPS),
    }
    if attr.type == "num":
        entry["range"] = {"min": values[0]["value"], "max": values[-1]["value"]} if values else None
    entry["values"] = values
    return entry


def _price_entry(session: Session, slug: str) -> dict[str, Any]:
    bounds = price_range(session, slug, {})
    return {
        "key": PRICE_KEY,
        "label": PRICE_LABEL,
        "key_alt": list(PRICE_KEY_ALT),
        "type": "num",
        "unit": PRICE_UNIT,
        "applies_when": None,
        "ops": list(PRICE_OPS),
        "range": {"min": bounds[0], "max": bounds[1]} if bounds else None,
        "values": [],
    }


def _category_entry(session: Session, category: Category) -> dict[str, Any]:
    attributes: list[dict[str, Any]] = []
    card_attributes: list[dict[str, Any]] = []
    for attr in sorted(category.attributes, key=lambda a: a.id):
        if not attr.agent_filterable:
            card_attributes.append({"key": attr.key, "label": attr.label, "unit": attr.unit})
            continue
        if attr.key == PRICE_KEY:
            raise CatalogDataError(f"{category.slug}: attribute key {PRICE_KEY!r} is reserved for the price filter")
        attributes.append(_attribute_entry(session, category.slug, attr))
    attributes.append(_price_entry(session, category.slug))
    return {
        "slug": category.slug,
        "label": category.label,
        "slug_alt": list(category.slug_alt),
        "product_count": count_products(session, category.slug, {}),
        "attributes": attributes,
        "card_attributes": card_attributes,
    }


def get_all_filters(session: Session) -> dict[str, Any]:
    """Словарь таксономии из БД (только неудалённые товары): категории по slug, атрибуты по `attributes.id`.

    Форма — как у `taxonomy.json`: у каждого атрибута `ops`, в конце `attributes` — фильтр `price`.
    Несогласованные данные — `CatalogDataError`.
    """
    categories = session.scalars(select(Category).order_by(Category.slug)).all()
    return {
        "version": TAXONOMY_VERSION,
        "source": _single(session, Product.source, "source"),
        "price_list_date": _single(session, Product.price_list_date, "price_list_date").isoformat(),
        "categories": [_category_entry(session, category) for category in categories],
    }


def refresh_filters(session: Session) -> Taxonomy:
    """Проверенная модель `get_all_filters`; вызывать при старте приложения и после импорта каталога."""
    return Taxonomy.model_validate(get_all_filters(session))


def category_list(tax: Taxonomy) -> list[dict[str, Any]]:
    """Список категорий для системного промпта: slug, название, синонимы, число товаров."""
    return [
        {"slug": c.slug, "label": c.label, "slug_alt": list(c.slug_alt), "product_count": c.product_count}
        for c in tax.categories
    ]
