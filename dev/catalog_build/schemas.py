"""Модели конфигов: профиль прайса, конфиг категории, записи дозаполнения.

Проверяются при загрузке; неизвестные ключи — ошибка.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from . import CatalogBuildError
from .transforms import TRANSFORMS

Scalar = bool | int | float | str
AttrType = Literal["enum", "num", "str", "bool"]

# Canonical unit → CSV column suffix (contract catalog_csv).
UNIT_SUFFIXES: dict[str, str] = {
    "GB": "gb",
    "MB": "mb",
    "GHz": "ghz",
    "MHz": "mhz",
    "W": "w",
    "MB/s": "mbps",
    "bit": "bit",
    "rpm": "rpm",
}


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)


def _check_regex(pattern: str) -> str:
    try:
        re.compile(pattern)
    except re.error as exc:
        raise ValueError(f"bad regex {pattern!r}: {exc}") from exc
    return pattern


# ---------------------------------------------------------------- price-list profile


class ColumnsCfg(_Strict):
    name: str
    price: str
    availability: str


class SectionCfg(_Strict):
    indent_per_level: int = Field(gt=0)


class AvailabilityCfg(_Strict):
    in_stock: list[str]
    out_of_stock: list[str]
    on_order_prefixes: list[str]


class ExcludeRule(_Strict):
    pattern: str
    reason: str

    @model_validator(mode="after")
    def _regex(self) -> ExcludeRule:
        _check_regex(self.pattern)
        return self


class PriceListProfile(_Strict):
    profile: str
    file: str
    sheet: str
    date_row: int = Field(gt=0)
    date_pattern: str
    data_start_row: int = Field(gt=0)
    columns: ColumnsCfg
    section: SectionCfg
    product_pattern: str
    availability: AvailabilityCfg
    sections: dict[str, str]
    exclude: list[ExcludeRule] = []

    @model_validator(mode="after")
    def _regexes(self) -> PriceListProfile:
        _check_regex(self.date_pattern)
        _check_regex(self.product_pattern)
        return self

    @property
    def categories(self) -> list[str]:
        return sorted(set(self.sections.values()))


# ---------------------------------------------------------------- category config


class Rule(_Strict):
    """Одно правило извлечения; правила атрибута идут по порядку, первое совпадение побеждает.

    `source: name` — очищенное наименование; `source: section` — название конечного раздела
    прайса (последний элемент `section_path`).
    """

    pattern: str
    source: Literal["name", "section"] = "name"
    group: int = Field(default=1, ge=0)
    ignore_case: bool = False
    value: Scalar | None = None
    template: str | None = None
    scale: float | None = None
    transform: str | None = None

    @model_validator(mode="after")
    def _check(self) -> Rule:
        _check_regex(self.pattern)
        if self.transform is not None and self.transform not in TRANSFORMS:
            raise ValueError(f"unknown transform {self.transform!r}")
        if self.value is not None and (self.template is not None or self.transform is not None):
            raise ValueError("rule with fixed `value` cannot have `template`/`transform`")
        return self

    def compiled(self) -> re.Pattern[str]:
        return re.compile(self.pattern, re.IGNORECASE if self.ignore_case else 0)


class Derive(_Strict):
    """Значение выводится из другого атрибута: первый regex из `map`, совпавший с ним."""

    from_: str = Field(alias="from")
    map: dict[str, str]

    @model_validator(mode="after")
    def _regexes(self) -> Derive:
        for pattern in self.map.values():
            _check_regex(pattern)
        return self


class AttributeCfg(_Strict):
    key: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    key_alt: list[str]
    label: str
    type: AttrType
    unit: str | None = None
    agent_filterable: bool
    rules: list[Rule] = []
    default: Scalar | None = None
    derive: Derive | None = None
    applies_when: dict[str, list[str]] | None = None
    normalize: dict[str, list[str]] = {}
    allowed: list[str] | None = None

    @model_validator(mode="before")
    @classmethod
    def _applies_when_lists(cls, data: Any) -> Any:
        if isinstance(data, dict) and isinstance(data.get("applies_when"), dict):
            data = dict(data)
            data["applies_when"] = {
                k: v if isinstance(v, list) else [v] for k, v in data["applies_when"].items()
            }
        return data

    @model_validator(mode="after")
    def _check(self) -> AttributeCfg:
        if self.unit is not None:
            if self.type != "num":
                raise ValueError(f"{self.key}: unit is allowed for num attributes only")
            if self.unit not in UNIT_SUFFIXES:
                raise ValueError(f"{self.key}: unknown unit {self.unit!r}")
        if self.derive is not None and self.rules:
            raise ValueError(f"{self.key}: use either `rules` or `derive`")
        if self.derive is None and not self.rules and self.default is None:
            raise ValueError(f"{self.key}: needs `rules`, `derive` or `default`")
        if self.type == "bool":
            for rule in self.rules:
                if not isinstance(rule.value, bool):
                    raise ValueError(f"{self.key}: bool rules need `value: true|false`")
        return self

    @property
    def column(self) -> str:
        if self.unit is None:
            return self.key
        suffix = UNIT_SUFFIXES[self.unit]
        return self.key if suffix == self.key else f"{self.key}_{suffix}"


class CategoryConfig(_Strict):
    slug: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    slug_alt: list[str]
    label: str
    attributes: list[AttributeCfg]

    @model_validator(mode="after")
    def _check(self) -> CategoryConfig:
        keys = [a.key for a in self.attributes]
        if len(keys) != len(set(keys)):
            raise ValueError("duplicate attribute keys")
        columns = [a.column for a in self.attributes]
        if len(columns) != len(set(columns)):
            raise ValueError("duplicate attribute columns")
        by_key = {a.key: a for a in self.attributes}
        for attr in self.attributes:
            if attr.derive is not None:
                src = by_key.get(attr.derive.from_)
                if src is None or src.derive is not None:
                    raise ValueError(f"{attr.key}: derive.from must be a rule-based attribute")
            for dep in (attr.applies_when or {}):
                if dep not in by_key or by_key[dep].applies_when:
                    raise ValueError(f"{attr.key}: applies_when on unknown/conditional {dep!r}")
        return self

    def attribute(self, key: str) -> AttributeCfg | None:
        return next((a for a in self.attributes if a.key == key), None)


class FillEntry(_Strict):
    """Значение, дописанное агентом (LLM) для пустой или ошибочной ячейки."""

    source_id: str = Field(pattern=r"^\d{6}$")
    key: str
    value: Scalar
    override: bool = False
    note: str


# ---------------------------------------------------------------- loading


def _load_yaml(path: Path) -> Any:
    if not path.is_file():
        raise CatalogBuildError(f"config not found: {path}")
    with path.open(encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def load_profile(path: Path) -> PriceListProfile:
    """Загружает и проверяет профиль раскладки прайса."""
    try:
        return PriceListProfile.model_validate(_load_yaml(path))
    except ValidationError as exc:
        raise CatalogBuildError(f"{path}: {exc}") from exc


def load_category(path: Path) -> CategoryConfig:
    """Загружает и проверяет конфиг категории; slug должен совпадать с именем файла."""
    try:
        cfg = CategoryConfig.model_validate(_load_yaml(path))
    except ValidationError as exc:
        raise CatalogBuildError(f"{path}: {exc}") from exc
    if cfg.slug != path.stem:
        raise CatalogBuildError(f"{path}: slug {cfg.slug!r} != file name")
    return cfg


def load_fill(path: Path) -> list[FillEntry]:
    """Загружает файл дозаполнения; отсутствие файла = пустой список."""
    if not path.is_file():
        return []
    data = _load_yaml(path) or []
    if not isinstance(data, list):
        raise CatalogBuildError(f"{path}: expected a list of entries")
    try:
        entries = [FillEntry.model_validate(item) for item in data]
    except ValidationError as exc:
        raise CatalogBuildError(f"{path}: {exc}") from exc
    seen: set[tuple[str, str]] = set()
    for entry in entries:
        pair = (entry.source_id, entry.key)
        if pair in seen:
            raise CatalogBuildError(f"{path}: duplicate entry {pair}")
        seen.add(pair)
    return entries
