"""ORM-таблицы каталога по контракту `db_schema`: категории, атрибуты, товары, значения (EAV)."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    false,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

ATTRIBUTE_TYPES = ("enum", "num", "str", "bool")
AVAILABILITY_CODES = ("in_stock", "out_of_stock", "on_order")
VALUE_ORIGINS = ("rule", "llm", "manual")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class Base(DeclarativeBase):
    """Базовый класс ORM с именованием ограничений и индексов."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class Category(Base):
    """Категория каталога (`cpu`, `gpu`, …)."""

    __tablename__ = "categories"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    slug: Mapped[str] = mapped_column(String(32), unique=True)
    slug_alt: Mapped[list[str]] = mapped_column(JSON)
    label: Mapped[str] = mapped_column(String(100))

    attributes: Mapped[list[Attribute]] = relationship(
        back_populates="category", cascade="all, delete-orphan", passive_deletes=True
    )


class Attribute(Base):
    """Определение атрибута категории (ключ фильтра или поле карточки)."""

    __tablename__ = "attributes"
    __table_args__ = (
        UniqueConstraint("category_id", "key"),
        CheckConstraint(_in("type", ATTRIBUTE_TYPES), name="type"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id", ondelete="CASCADE"))
    key: Mapped[str] = mapped_column(String(50))
    key_alt: Mapped[list[str]] = mapped_column(JSON)
    label: Mapped[str] = mapped_column(String(100))
    type: Mapped[str] = mapped_column(String(8))
    unit: Mapped[str | None] = mapped_column(String(16))
    agent_filterable: Mapped[bool] = mapped_column(Boolean)
    applies_when: Mapped[dict[str, Any] | None] = mapped_column(JSON)

    category: Mapped[Category] = relationship(back_populates="attributes")


class Product(Base):
    """Товар прайс-листа; `is_deleted` — мягкое удаление (нет в последнем прайсе)."""

    __tablename__ = "products"
    __table_args__ = (
        CheckConstraint(_in("availability", AVAILABILITY_CODES), name="availability"),
        Index("ix_products_cat_deleted_avail", "category_id", "is_deleted", "availability"),
        Index("ix_products_cat_price", "category_id", "price"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id"))
    source: Mapped[str] = mapped_column(String(200))
    source_id: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(500))
    name_raw: Mapped[str] = mapped_column(Text)
    model_code: Mapped[str | None] = mapped_column(String(200))
    price: Mapped[Decimal] = mapped_column(Numeric(12, 2, asdecimal=True))
    availability: Mapped[str] = mapped_column(String(16))
    section_path: Mapped[str] = mapped_column(String(300))
    price_list_date: Mapped[date] = mapped_column(Date)
    is_deleted: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    imported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    category: Mapped[Category] = relationship()
    values: Mapped[list[ProductAttribute]] = relationship(
        back_populates="product", cascade="all, delete-orphan", passive_deletes=True
    )


class ProductAttribute(Base):
    """Значение атрибута товара; неизвестное значение — отсутствие строки."""

    __tablename__ = "product_attributes"
    __table_args__ = (
        UniqueConstraint("product_id", "attribute_id"),
        CheckConstraint(_in("origin", VALUE_ORIGINS), name="origin"),
        Index("ix_pa_attr_str", "attribute_id", "value_str"),
        Index("ix_pa_attr_num", "attribute_id", "value_num"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"))
    attribute_id: Mapped[int] = mapped_column(ForeignKey("attributes.id", ondelete="CASCADE"))
    value_str: Mapped[str | None] = mapped_column(String(200))
    value_num: Mapped[float | None] = mapped_column(Float)
    unit: Mapped[str | None] = mapped_column(String(16))
    origin: Mapped[str] = mapped_column(String(8))

    product: Mapped[Product] = relationship(back_populates="values")
    attribute: Mapped[Attribute] = relationship()
