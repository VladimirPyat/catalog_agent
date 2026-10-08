"""Таксономия каталога (контракт `taxonomy`): модели JSON, загрузка, валидатор фильтров.

Валидатор — чистая функция: без БД и без исключений на плохой ввод; ошибки
возвращаются данными (их получит модель вместе со списком допустимых значений).
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

AttrType = Literal["enum", "num", "str", "bool"]
ErrorReason = Literal["unknown_category", "unknown_key", "bad_op", "bad_type", "unknown_value"]
Scalar = bool | int | float | str

NUM_OPS = ("$eq", "$in", "$gte", "$lte")
SCALAR_OPS = ("$eq", "$in")


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ValueCount(_Model):
    """Значение атрибута и число товаров с ним."""

    value: Scalar
    count: int


class NumRange(_Model):
    """Диапазон присутствующих числовых значений."""

    min: int | float
    max: int | float


class TaxAttribute(_Model):
    """Атрибут, по которому агент может фильтровать."""

    key: str
    label: str
    key_alt: list[str]
    type: AttrType
    unit: str | None
    applies_when: dict[str, list[str]] | None
    range: NumRange | None = None
    values: list[ValueCount]


class CardAttribute(_Model):
    """Атрибут карточки товара (не попадает в схемы инструментов)."""

    key: str
    label: str
    unit: str | None


class TaxCategory(_Model):
    """Категория таксономии."""

    slug: str
    label: str
    slug_alt: list[str]
    product_count: int
    attributes: list[TaxAttribute]
    card_attributes: list[CardAttribute]

    def attribute(self, key: str) -> TaxAttribute | None:
        return next((a for a in self.attributes if a.key == key), None)


class Taxonomy(_Model):
    """Корень файла `taxonomy.json`."""

    version: int
    source: str
    price_list_date: date
    categories: list[TaxCategory]

    def category(self, slug: str) -> TaxCategory | None:
        return next((c for c in self.categories if c.slug == slug), None)


class FilterError(_Model):
    """Ошибка фильтра: поле, причина и допустимые варианты."""

    field: str
    reason: ErrorReason
    allowed: list[Any]


class FilterValidation(_Model):
    """Итог проверки: `ok` + нормализованные фильтры либо список ошибок."""

    ok: bool
    filters: dict[str, dict[str, Any]] | None = None
    errors: list[FilterError] = []


def load_taxonomy(path: Path) -> Taxonomy:
    """Читает и проверяет `taxonomy.json`."""
    return Taxonomy.model_validate_json(path.read_bytes())


def _fold(text: str) -> str:
    return " ".join(text.split()).casefold()


class _BadValue(Exception):
    def __init__(self, reason: ErrorReason) -> None:
        super().__init__(reason)
        self.reason = reason


def _normalize_scalar(attr: TaxAttribute, value: Any) -> Scalar:
    """Значение → каноническое написание; `_BadValue` при несоответствии типу или списку."""
    if attr.type == "num":
        if isinstance(value, bool) or not isinstance(value, int | float):
            raise _BadValue("bad_type")
        return float(value)
    if attr.type == "bool":
        if isinstance(value, bool):
            flag = value
        elif isinstance(value, str):
            folded = _fold(value)
            if folded not in ("true", "false"):
                raise _BadValue("unknown_value")
            flag = folded == "true"
        else:
            raise _BadValue("bad_type")
        if not any(v.value is flag for v in attr.values):
            raise _BadValue("unknown_value")
        return flag
    if not isinstance(value, str):
        raise _BadValue("bad_type")
    folded = _fold(value)
    for item in attr.values:
        if isinstance(item.value, str) and _fold(item.value) == folded:
            return item.value
    raise _BadValue("unknown_value")


def _num_in_values(attr: TaxAttribute, number: float) -> bool:
    return any(
        not isinstance(v.value, bool) and isinstance(v.value, int | float) and float(v.value) == number
        for v in attr.values
    )


def _check_key(attr: TaxAttribute, ops: Any) -> tuple[dict[str, Any], list[FilterError]]:
    valid_ops = list(NUM_OPS if attr.type == "num" else SCALAR_OPS)
    allowed_values = [v.value for v in attr.values]
    errors: list[FilterError] = []
    out: dict[str, Any] = {}

    def fail(reason: ErrorReason, allowed: list[Any]) -> None:
        errors.append(FilterError(field=attr.key, reason=reason, allowed=allowed))

    if not isinstance(ops, Mapping):
        fail("bad_type", valid_ops)
        return out, errors
    if not ops:
        fail("bad_op", valid_ops)
        return out, errors

    for op, value in ops.items():
        if op not in valid_ops:
            fail("bad_op", valid_ops)
            continue
        if op == "$in":
            if not isinstance(value, list) or not value:
                fail("bad_type", allowed_values)
                continue
            items = value
        elif isinstance(value, list | tuple | Mapping):
            fail("bad_type", allowed_values)
            continue
        else:
            items = [value]

        normalized: list[Scalar] = []
        for item in items:
            try:
                canon = _normalize_scalar(attr, item)
            except _BadValue as exc:
                fail(exc.reason, allowed_values)
                continue
            if attr.type == "num" and op in ("$eq", "$in") and not _num_in_values(attr, float(canon)):
                fail("unknown_value", allowed_values)
                continue
            normalized.append(canon)
        if len(normalized) == len(items):
            out[op] = normalized if op == "$in" else normalized[0]
    return out, errors


def validate_filters(tax: Taxonomy, category: Any, filters: Any) -> FilterValidation:
    """Проверяет фильтры `{key: {op: value}}` для категории; собирает все ошибки."""
    cat = tax.category(category) if isinstance(category, str) else None
    if cat is None:
        return FilterValidation(
            ok=False,
            errors=[
                FilterError(
                    field="category", reason="unknown_category", allowed=[c.slug for c in tax.categories]
                )
            ],
        )
    agent_keys = [a.key for a in cat.attributes]
    if not isinstance(filters, Mapping):
        return FilterValidation(
            ok=False, errors=[FilterError(field="filters", reason="bad_type", allowed=agent_keys)]
        )

    errors: list[FilterError] = []
    normalized: dict[str, dict[str, Any]] = {}
    for key, ops in filters.items():
        attr = cat.attribute(key) if isinstance(key, str) else None
        if attr is None:
            errors.append(FilterError(field=str(key), reason="unknown_key", allowed=agent_keys))
            continue
        out, key_errors = _check_key(attr, ops)
        errors.extend(key_errors)
        if not key_errors:
            normalized[key] = out
    if errors:
        return FilterValidation(ok=False, errors=errors)
    return FilterValidation(ok=True, filters=normalized)
