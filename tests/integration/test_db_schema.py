"""Схема БД: миграции alembic, совпадение с ORM, внешние ключи и check-ограничения."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from alembic import command
from catalog_testlib import alembic_config, migrated_engine
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from db.orm import Attribute, Category, Product, ProductAttribute
from db.session import make_engine

TABLES = {"categories", "attributes", "products", "product_attributes", "alembic_version"}


def test_upgrade_creates_tables(tmp_path: Path) -> None:
    """[DB-1]"""
    engine = migrated_engine(tmp_path / "db.sqlite3")
    assert set(inspect(engine).get_table_names()) == TABLES
    engine.dispose()


def test_orm_matches_migration(tmp_path: Path) -> None:
    """[DB-2] `alembic check` после upgrade не находит расхождений."""
    url = f"sqlite:///{tmp_path / 'db.sqlite3'}"
    cfg = alembic_config(url)
    command.upgrade(cfg, "head")
    command.check(cfg)


def test_downgrade_and_upgrade_again(tmp_path: Path) -> None:
    """[DB-3]"""
    url = f"sqlite:///{tmp_path / 'db.sqlite3'}"
    cfg = alembic_config(url)
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "base")
    engine = make_engine(url)
    assert set(inspect(engine).get_table_names()) == {"alembic_version"}
    engine.dispose()
    command.upgrade(cfg, "head")
    engine = make_engine(url)
    assert set(inspect(engine).get_table_names()) == TABLES
    engine.dispose()


def test_foreign_keys_enforced(tmp_path: Path) -> None:
    """[DB-4] `make_engine` включает PRAGMA foreign_keys."""
    engine = migrated_engine(tmp_path / "db.sqlite3")
    with engine.connect() as conn:
        assert conn.execute(text("PRAGMA foreign_keys")).scalar() == 1
        with pytest.raises(IntegrityError):
            conn.execute(
                text(
                    "INSERT INTO product_attributes (product_id, attribute_id, value_str, origin) "
                    "VALUES (999, 999, 'x', 'rule')"
                )
            )
    engine.dispose()


def _seed(session: Session) -> tuple[Category, Attribute, Product]:
    category = Category(slug="cpu", slug_alt=[], label="Процессоры")
    attribute = Attribute(key="brand", key_alt=[], label="Бренд", type="enum", agent_filterable=True)
    category.attributes.append(attribute)
    product = Product(
        category=category,
        source="1sm_price.xlsx",
        source_id="000001",
        name="x",
        name_raw="x",
        price=Decimal("1.00"),
        availability="in_stock",
        section_path="a/b",
        price_list_date=date(2026, 10, 6),
        imported_at=datetime.now(UTC),
    )
    session.add_all([category, product])
    session.flush()
    return category, attribute, product


@pytest.mark.parametrize("case", ["availability", "attribute_type", "origin"])
def test_check_constraints(tmp_path: Path, case: str) -> None:
    """[DB-5] availability='sold', type='date', origin='ai' отклоняются."""
    engine = migrated_engine(tmp_path / "db.sqlite3")
    with Session(engine) as session:
        category, attribute, product = _seed(session)
        if case == "availability":
            product.availability = "sold"
        elif case == "attribute_type":
            attribute.type = "date"
        else:
            session.add(
                ProductAttribute(product_id=product.id, attribute_id=attribute.id, value_str="Intel", origin="ai")
            )
        with pytest.raises(IntegrityError):
            session.flush()
    engine.dispose()
