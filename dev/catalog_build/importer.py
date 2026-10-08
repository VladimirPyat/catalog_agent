"""Шаг `import`: итоговые CSV + конфиги категорий → БД (контракт `db_schema`).

Каждая категория — отдельная транзакция; ошибка откатывает только её. Товары
обновляются по `source_id`, запись меняется только при отличиях (идемпотентность).
"""

from __future__ import annotations

import csv
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal

from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session, selectinload

from db.orm import AVAILABILITY_CODES, Attribute, Category, Product, ProductAttribute

from . import CATEGORIES_DIR, PROJECT_ROOT, CatalogBuildError
from .extract import _Attr, category_slugs, to_cell
from .prep import BASE_COLUMNS
from .schemas import AttributeCfg, CategoryConfig, FillEntry, load_category, load_fill
from .text import parse_number, read_csv

MissingMode = Literal["keep", "mark-deleted"]
MISSING_MODES: tuple[MissingMode, ...] = ("keep", "mark-deleted")
ALEMBIC_INI = PROJECT_ROOT / "alembic.ini"

# (attribute_id, value_str, value_num, unit, origin)
ValueKey = tuple[int, str | None, float | None, str | None, str]

_PRODUCT_FIELDS = (
    "category_id",
    "source",
    "name",
    "name_raw",
    "model_code",
    "price",
    "availability",
    "section_path",
    "price_list_date",
    "is_deleted",
)


@dataclass
class ImportStats:
    """Итог импорта категории.

    `inserted + updated + unchanged + restored = rows`; `restored` — товар вернулся
    в прайс после мягкого удаления. `missing` — `source_id` товаров категории, которых
    нет в CSV; при `mark-deleted` они же помечены (`marked_deleted`). `values` — число
    строк значений у товаров CSV.
    """

    rows: int = 0
    inserted: int = 0
    updated: int = 0
    unchanged: int = 0
    restored: int = 0
    missing: list[str] = field(default_factory=list)
    marked_deleted: int = 0
    values: int = 0


@dataclass(frozen=True)
class _ParsedValue:
    key: str
    value_str: str
    value_num: float | None
    unit: str | None
    origin: str


@dataclass(frozen=True)
class _ParsedRow:
    source_id: str
    fields: dict[str, Any]
    values: list[_ParsedValue]


def check_schema_at_head(engine: Engine) -> None:
    """Проверяет, что БД на последней ревизии alembic; иначе `CatalogBuildError`."""
    head = ScriptDirectory.from_config(Config(str(ALEMBIC_INI))).get_current_head()
    with engine.connect() as conn:
        current = MigrationContext.configure(conn).get_current_revision()
    if current is None or current != head:
        raise CatalogBuildError("DB schema is not at head; run: uv run --locked alembic upgrade head")


def _read_header(path: Path) -> list[str]:
    with path.open(encoding="utf-8", newline="") as fh:
        return next(csv.reader(fh), [])


def _check_header(slug: str, header: Sequence[str], cfg: CategoryConfig) -> None:
    expected = BASE_COLUMNS + [a.column for a in cfg.attributes]
    extra = sorted(set(header) - set(expected))
    missing = sorted(set(expected) - set(header))
    if extra or missing:
        raise CatalogBuildError(f"{slug}.csv: header mismatch: extra={extra} missing={missing}")


def _fill_matches(attr: _Attr, entry: FillEntry, cell: str) -> bool:
    """Ячейка CSV совпадает со значением из fill-файла (числа — по значению)."""
    expected = attr.coerce(entry.value)
    if isinstance(expected, Decimal):
        return parse_number(cell) == expected
    return to_cell(expected) == cell


def _parse_value(
    sid: str, attr: _Attr, cell: str, fill: dict[tuple[str, str], FillEntry]
) -> _ParsedValue:
    cfg: AttributeCfg = attr.cfg
    where = f"{sid}/{cfg.column}"
    value_num: float | None = None
    unit: str | None = None
    if cfg.type == "num":
        try:
            value_num = float(parse_number(cell))
        except ValueError as exc:
            raise CatalogBuildError(f"{where}: {exc}") from exc
        unit = cfg.unit
    elif cfg.type == "bool":
        if cell not in ("true", "false"):
            raise CatalogBuildError(f"{where}: expected true/false, got {cell!r}")
        value_num = 1.0 if cell == "true" else 0.0
    elif cfg.type == "enum" and cfg.allowed is not None and cell not in cfg.allowed:
        raise CatalogBuildError(f"{where}: {cell!r} not in allowed {cfg.allowed}")
    entry = fill.get((sid, cfg.key))
    origin = "llm" if entry is not None and _fill_matches(attr, entry, cell) else "rule"
    return _ParsedValue(cfg.key, cell, value_num, unit, origin)


def _parse_row(
    slug: str,
    category_id: int,
    row: dict[str, str],
    attrs: Sequence[_Attr],
    fill: dict[tuple[str, str], FillEntry],
) -> _ParsedRow:
    sid = row["source_id"]
    if row["category"] != slug:
        raise CatalogBuildError(f"{sid}/category: {row['category']!r} != {slug!r}")
    if row["availability"] not in AVAILABILITY_CODES:
        raise CatalogBuildError(f"{sid}/availability: unknown code {row['availability']!r}")
    try:
        price = parse_number(row["price"])
    except ValueError as exc:
        raise CatalogBuildError(f"{sid}/price: {exc}") from exc
    try:
        price_list_date = date.fromisoformat(row["price_list_date"])
    except ValueError as exc:
        raise CatalogBuildError(f"{sid}/price_list_date: {exc}") from exc
    fields: dict[str, Any] = {
        "category_id": category_id,
        "source": row["source"],
        "name": row["name"],
        "name_raw": row["name_raw"],
        "model_code": row["model_code"] or None,
        "price": price,
        "availability": row["availability"],
        "section_path": row["section_path"],
        "price_list_date": price_list_date,
        "is_deleted": False,
    }
    values = [
        _parse_value(sid, attr, row[attr.cfg.column], fill) for attr in attrs if row[attr.cfg.column] != ""
    ]
    return _ParsedRow(sid, fields, values)


def _upsert_category(session: Session, cfg: CategoryConfig) -> tuple[Category, dict[str, Attribute]]:
    category = session.scalars(
        select(Category).where(Category.slug == cfg.slug).options(selectinload(Category.attributes))
    ).one_or_none()
    if category is None:
        category = Category(slug=cfg.slug, slug_alt=[], label=cfg.label)
        session.add(category)
    category.slug_alt = list(cfg.slug_alt)
    category.label = cfg.label

    existing = {a.key: a for a in category.attributes}
    stale = sorted(set(existing) - {a.key for a in cfg.attributes})
    if stale:
        raise CatalogBuildError(f"{cfg.slug}: attributes in DB but not in config: {stale}")
    by_key: dict[str, Attribute] = {}
    for attr_cfg in cfg.attributes:
        attr = existing.get(attr_cfg.key)
        if attr is None:
            attr = Attribute(key=attr_cfg.key)
            category.attributes.append(attr)
        attr.key_alt = list(attr_cfg.key_alt)
        attr.label = attr_cfg.label
        attr.type = attr_cfg.type
        attr.unit = attr_cfg.unit
        attr.agent_filterable = attr_cfg.agent_filterable
        attr.applies_when = (
            {k: list(v) for k, v in attr_cfg.applies_when.items()} if attr_cfg.applies_when else None
        )
        by_key[attr_cfg.key] = attr
    session.flush()
    return category, by_key


def _value_set(values: Sequence[ProductAttribute]) -> set[ValueKey]:
    return {(v.attribute_id, v.value_str, v.value_num, v.unit, v.origin) for v in values}


def _import_category(
    session: Session, slug: str, csv_dir: Path, missing_mode: MissingMode
) -> ImportStats:
    cfg = load_category(CATEGORIES_DIR / f"{slug}.yaml")
    fill = {(e.source_id, e.key): e for e in load_fill(CATEGORIES_DIR / f"{slug}.fill.yaml")}
    path = csv_dir / f"{slug}.csv"
    if not path.is_file():
        raise CatalogBuildError(f"{path} not found: run `build` first")
    _check_header(slug, _read_header(path), cfg)
    rows = read_csv(path)

    category, attr_by_key = _upsert_category(session, cfg)
    attrs = [_Attr(a) for a in cfg.attributes]
    parsed = [_parse_row(slug, category.id, row, attrs, fill) for row in rows]
    ids = [p.source_id for p in parsed]
    if len(ids) != len(set(ids)):
        raise CatalogBuildError(f"{slug}.csv: duplicate source_id")

    existing = {
        p.source_id: p
        for p in session.scalars(
            select(Product).where(Product.source_id.in_(ids)).options(selectinload(Product.values))
        )
    }
    now = datetime.now(UTC)
    stats = ImportStats(rows=len(parsed))
    for item in parsed:
        new_values = [
            ProductAttribute(
                attribute_id=attr_by_key[v.key].id,
                value_str=v.value_str,
                value_num=v.value_num,
                unit=v.unit,
                origin=v.origin,
            )
            for v in item.values
        ]
        stats.values += len(new_values)
        product = existing.get(item.source_id)
        if product is None:
            session.add(Product(source_id=item.source_id, imported_at=now, values=new_values, **item.fields))
            stats.inserted += 1
            continue

        fields_differ = any(getattr(product, k) != item.fields[k] for k in _PRODUCT_FIELDS)
        values_differ = _value_set(product.values) != _value_set(new_values)
        if not fields_differ and not values_differ:
            stats.unchanged += 1
            continue
        if product.is_deleted:
            stats.restored += 1
        else:
            stats.updated += 1
        for k in _PRODUCT_FIELDS:
            setattr(product, k, item.fields[k])
        product.imported_at = now
        if values_differ:
            product.values.clear()
            session.flush()
            product.values.extend(new_values)

    seen = set(ids)
    gone = session.scalars(
        select(Product)
        .where(Product.category_id == category.id, Product.is_deleted.is_(False))
        .order_by(Product.source_id)
    ).all()
    for product in gone:
        if product.source_id in seen:
            continue
        stats.missing.append(product.source_id)
        if missing_mode == "mark-deleted":
            product.is_deleted = True
            product.imported_at = now
            stats.marked_deleted += 1
    return stats


def run_import(
    engine: Engine,
    csv_dir: Path,
    categories: list[str] | None = None,
    missing: MissingMode = "keep",
) -> dict[str, ImportStats]:
    """Импортирует категории (по умолчанию все с конфигом); каждая — своя транзакция."""
    if missing not in MISSING_MODES:
        raise CatalogBuildError(f"unknown --missing mode {missing!r}; expected one of {MISSING_MODES}")
    check_schema_at_head(engine)
    available = category_slugs()
    selected = available if categories is None else categories
    unknown = sorted(set(selected) - set(available))
    if unknown:
        raise CatalogBuildError(f"no category config for: {unknown}")

    result: dict[str, ImportStats] = {}
    for slug in selected:
        with Session(engine) as session:
            try:
                with session.begin():
                    result[slug] = _import_category(session, slug, csv_dir, missing)
            except CatalogBuildError as exc:
                raise CatalogBuildError(f"import {slug}: {exc}") from exc
    return result
