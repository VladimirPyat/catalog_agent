"""Шаг `taxonomy`: снимок `get_all_filters` (БД, только неудалённые товары) → `taxonomy.json` + `.sha256`.

Сама таксономия вычисляется в `src/catalog/filters.py`; здесь — сверка БД с конфигами
категорий и запись детерминированного файла по контракту `taxonomy`.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from catalog.filters import TAXONOMY_VERSION, CatalogDataError, get_all_filters
from catalog.taxonomy import load_taxonomy
from db.orm import Category

from . import CATEGORIES_DIR, CatalogBuildError
from .schemas import load_category

__all__ = ["HASH_FILE", "TAXONOMY_FILE", "TAXONOMY_VERSION", "build_taxonomy", "write_taxonomy"]

TAXONOMY_FILE = "taxonomy.json"
HASH_FILE = "taxonomy.sha256"


def _check_category(session: Session, slug: str, categories_dir: Path) -> None:
    cfg = load_category(categories_dir / f"{slug}.yaml")
    category = session.scalars(select(Category).where(Category.slug == slug)).one_or_none()
    if category is None:
        raise CatalogBuildError(f"taxonomy: category {slug!r} is not in the DB; run `import` first")
    db_keys = {a.key for a in category.attributes}
    if db_keys != {a.key for a in cfg.attributes}:
        raise CatalogBuildError(f"taxonomy: {slug} attributes in DB differ from config; run `import` first")


def build_taxonomy(session: Session, categories_dir: Path = CATEGORIES_DIR) -> dict[str, Any]:
    """Сверяет БД с конфигами категорий и возвращает `get_all_filters(session)`."""
    slugs = sorted(p.stem for p in categories_dir.glob("*.yaml") if not p.stem.endswith(".fill"))
    for slug in slugs:
        _check_category(session, slug, categories_dir)
    try:
        return get_all_filters(session)
    except CatalogDataError as exc:
        raise CatalogBuildError(f"taxonomy: {exc}") from exc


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
