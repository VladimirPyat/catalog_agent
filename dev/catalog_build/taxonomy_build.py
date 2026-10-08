"""Шаг `taxonomy`: БД (только неудалённые товары) + конфиги категорий → `taxonomy.json` + `.sha256`.

Форма, порядок ключей и сортировка — по контракту `taxonomy`; файл детерминирован.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from catalog.taxonomy import load_taxonomy
from db.orm import Attribute, Category, Product, ProductAttribute

from . import CATEGORIES_DIR, CatalogBuildError
from .schemas import load_category

TAXONOMY_VERSION = 1
TAXONOMY_FILE = "taxonomy.json"
HASH_FILE = "taxonomy.sha256"


def _json_number(value: float) -> int | float:
    return int(value) if float(value).is_integer() else float(value)


def _single(session: Session, column: Any, name: str) -> Any:
    values = session.scalars(select(column).where(Product.is_deleted.is_(False)).distinct()).all()
    if len(values) != 1:
        raise CatalogBuildError(f"taxonomy: expected one distinct {name} over products, got {sorted(values)}")
    return values[0]


def _value_counts(session: Session, attr: Attribute) -> list[dict[str, Any]]:
    column: Any = ProductAttribute.value_num if attr.type == "num" else ProductAttribute.value_str
    rows = session.execute(
        select(column, func.count())
        .join(Product, ProductAttribute.product_id == Product.id)
        .where(ProductAttribute.attribute_id == attr.id, Product.is_deleted.is_(False))
        .group_by(column)
    ).all()
    if attr.type == "num":
        nums = sorted((float(v), int(c)) for v, c in rows if v is not None)
        return [{"value": _json_number(v), "count": c} for v, c in nums]
    items: list[tuple[Any, int]]
    if attr.type == "bool":
        items = [(v == "true", int(c)) for v, c in rows if v is not None]
    else:
        items = [(v, int(c)) for v, c in rows if v is not None]
    items.sort(key=lambda vc: (-vc[1], str(vc[0]).lower() if isinstance(vc[0], bool) else vc[0]))
    return [{"value": v, "count": c} for v, c in items]


def _category_entry(session: Session, slug: str, categories_dir: Path) -> dict[str, Any]:
    cfg = load_category(categories_dir / f"{slug}.yaml")
    category = session.scalars(select(Category).where(Category.slug == slug)).one_or_none()
    if category is None:
        raise CatalogBuildError(f"taxonomy: category {slug!r} is not in the DB; run `import` first")
    db_attrs = {a.key: a for a in category.attributes}
    cfg_keys = [a.key for a in cfg.attributes]
    if set(db_attrs) != set(cfg_keys):
        raise CatalogBuildError(f"taxonomy: {slug} attributes in DB differ from config; run `import` first")

    product_count = session.scalar(
        select(func.count())
        .select_from(Product)
        .where(Product.category_id == category.id, Product.is_deleted.is_(False))
    )
    attributes: list[dict[str, Any]] = []
    card_attributes: list[dict[str, Any]] = []
    for key in cfg_keys:
        attr = db_attrs[key]
        if not attr.agent_filterable:
            card_attributes.append({"key": attr.key, "label": attr.label, "unit": attr.unit})
            continue
        values = _value_counts(session, attr)
        entry: dict[str, Any] = {
            "key": attr.key,
            "label": attr.label,
            "key_alt": list(attr.key_alt),
            "type": attr.type,
            "unit": attr.unit,
            "applies_when": attr.applies_when,
        }
        if attr.type == "num":
            entry["range"] = {"min": values[0]["value"], "max": values[-1]["value"]} if values else None
        entry["values"] = values
        attributes.append(entry)

    return {
        "slug": category.slug,
        "label": category.label,
        "slug_alt": list(category.slug_alt),
        "product_count": int(product_count or 0),
        "attributes": attributes,
        "card_attributes": card_attributes,
    }


def build_taxonomy(session: Session, categories_dir: Path = CATEGORIES_DIR) -> dict[str, Any]:
    """Собирает словарь таксономии из БД и конфигов категорий (порядок — по slug)."""
    slugs = sorted(p.stem for p in categories_dir.glob("*.yaml") if not p.stem.endswith(".fill"))
    return {
        "version": TAXONOMY_VERSION,
        "source": _single(session, Product.source, "source"),
        "price_list_date": _single(session, Product.price_list_date, "price_list_date").isoformat(),
        "categories": [_category_entry(session, slug, categories_dir) for slug in slugs],
    }


def write_taxonomy(data: dict[str, Any], out_dir: Path) -> Path:
    """Пишет `taxonomy.json` и `taxonomy.sha256`; проверяет, что файл читается `load_taxonomy`."""
    out_dir.mkdir(parents=True, exist_ok=True)
    payload = (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    path = out_dir / TAXONOMY_FILE
    path.write_bytes(payload)
    (out_dir / HASH_FILE).write_text(hashlib.sha256(payload).hexdigest() + "\n", encoding="utf-8")
    try:
        load_taxonomy(path)
    except ValidationError as exc:
        raise CatalogBuildError(f"{path}: does not match the taxonomy schema: {exc}") from exc
    return path
