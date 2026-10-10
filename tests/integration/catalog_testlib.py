"""Хелперы тестов S0-B: временная БД (миграции + импорт реальных CSV), CSV-оракул.

Тесты никогда не трогают `data/db/catalog.db` и `data/taxonomy/`: каждая БД — SQLite во
временной папке. Ожидаемые значения берутся из CSV простым чтением (`csv`), без кода импорта.
"""

from __future__ import annotations

import csv
from collections.abc import Callable
from pathlib import Path
from typing import Any

import yaml
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from db.orm import Product
from db.session import make_engine
from dev.catalog_build.importer import run_import

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CSV_DIR = PROJECT_ROOT / "data" / "catalog_ready"
CATEGORIES_DIR = PROJECT_ROOT / "config" / "categories"
SLUGS = ("cpu", "gpu", "motherboard", "ram", "storage")
EXPECTED_ROWS = {"cpu": 62, "gpu": 105, "motherboard": 202, "ram": 283, "storage": 347}
BASE_COLUMN_COUNT = 10

Row = dict[str, str]


def alembic_config(url: str) -> Config:
    cfg = Config(str(PROJECT_ROOT / "alembic.ini"))
    cfg.attributes["db_url"] = url
    cfg.attributes["configure_logger"] = False
    return cfg


def migrated_engine(db_path: Path) -> Engine:
    """Пустая SQLite-БД на последней ревизии alembic."""
    url = f"sqlite:///{db_path}"
    command.upgrade(alembic_config(url), "head")
    return make_engine(url)


def imported_engine(db_path: Path, csv_dir: Path = CSV_DIR) -> Engine:
    engine = migrated_engine(db_path)
    run_import(engine, csv_dir)
    return engine


def read_rows(path: Path) -> list[Row]:
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def read_header(path: Path) -> list[str]:
    with path.open(encoding="utf-8", newline="") as fh:
        return next(csv.reader(fh))


def write_rows(path: Path, header: list[str], rows: list[Row]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=header, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def csv_rows(slug: str) -> list[Row]:
    return read_rows(CSV_DIR / f"{slug}.csv")


def category_yaml(slug: str) -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load((CATEGORIES_DIR / f"{slug}.yaml").read_text(encoding="utf-8"))
    return data


def fill_entries(slug: str) -> list[dict[str, Any]]:
    path = CATEGORIES_DIR / f"{slug}.fill.yaml"
    if not path.exists():
        return []
    return list(yaml.safe_load(path.read_text(encoding="utf-8")) or [])


def attribute_columns(slug: str) -> list[tuple[dict[str, Any], str]]:
    """(атрибут из YAML, столбец CSV): атрибутные столбцы идут после базовых в порядке конфига."""
    attrs = category_yaml(slug)["attributes"]
    columns = read_header(CSV_DIR / f"{slug}.csv")[BASE_COLUMN_COUNT:]
    assert len(columns) == len(attrs), f"{slug}: {columns} vs {[a['key'] for a in attrs]}"
    for attr, column in zip(attrs, columns, strict=True):
        assert column == attr["key"] or column.startswith(attr["key"] + "_"), (attr["key"], column)
    return list(zip(attrs, columns, strict=True))


def oracle_value(attr_type: str, cell: str) -> Any:
    """Ячейка CSV → значение в терминах фильтра (num → float, bool → bool)."""
    if attr_type == "num":
        return float(cell)
    if attr_type == "bool":
        return cell == "true"
    return cell


def oracle(slug: str, predicate: Callable[[dict[str, Any]], bool]) -> set[str]:
    """`source_id` строк CSV, для которых `predicate(values)` истинно; values — по ключам атрибутов."""
    result: set[str] = set()
    cols = attribute_columns(slug)
    for row in csv_rows(slug):
        values = {a["key"]: (oracle_value(a["type"], row[c]) if row[c] != "" else None) for a, c in cols}
        if predicate(values):
            result.add(row["source_id"])
    return result


def oracle_values(slug: str) -> list[dict[str, Any]]:
    """Строки CSV в терминах фильтров: ключи атрибутов + `price` (float), `availability`, `source_id`."""
    cols = attribute_columns(slug)
    out: list[dict[str, Any]] = []
    for row in csv_rows(slug):
        values = {a["key"]: (oracle_value(a["type"], row[c]) if row[c] != "" else None) for a, c in cols}
        values.update(price=float(row["price"]), availability=row["availability"], source_id=row["source_id"])
        out.append(values)
    return out


def db_ids(engine: Engine) -> dict[str, int]:
    """`source_id` → `products.id` одним SELECT (не через тестируемый код)."""
    with Session(engine) as s:
        rows = s.execute(select(Product.id, Product.source_id)).all()
    mapping = {source_id: pid for pid, source_id in rows}
    assert len(mapping) == len(rows), "source_id is not unique across categories"
    return mapping
