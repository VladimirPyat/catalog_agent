"""Аргументы и результаты инструментов каталога (контракт `tools_api`)."""

from __future__ import annotations

from typing import Annotated, Any, Literal, TypedDict

from pydantic import BaseModel, ConfigDict, Field

ToolErrorReason = Literal[
    "unknown_category",
    "unknown_key",
    "bad_op",
    "bad_type",
    "unknown_value",
    "unknown_tool",
    "bad_json",
    "bad_arg",
]

# Largest value SQLite accepts in LIMIT (signed 64-bit INTEGER).
MAX_LIMIT = 2**63 - 1


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class FiltersByCategoryArgs(_Model):
    """Аргументы `filters_by_category`."""

    category: str


class SearchArgs(_Model):
    """Аргументы `search_with_filters`: категория и фильтры `{key: {op: value}}`."""

    category: str
    filters: dict[str, Any] = {}


class OptionsArgs(SearchArgs):
    """Аргументы `get_options`: + ключи, по которым нужны варианты."""

    keys: list[str] | None = None


class ProductsArgs(SearchArgs):
    """Аргументы `get_products`: + предел числа id."""

    limit: Annotated[int, Field(strict=True, ge=1, le=MAX_LIMIT)] | None = None


class ToolError(_Model):
    """Ошибка для модели: поле, причина, допустимые варианты, ближайшие подсказки."""

    field: str
    reason: ToolErrorReason
    allowed: list[Any] = []
    suggest: list[Any] = []


class ValueCountDict(TypedDict):
    value: bool | int | float | str
    count: int


class RangeDict(TypedDict):
    min: int | float
    max: int | float


class FiltersByCategoryResult(TypedDict):
    status: Literal["ok", "invalid"]
    category: str | None
    label: str | None
    product_count: int | None
    filters: list[dict[str, Any]]
    errors: list[dict[str, Any]]


class SearchResult(TypedDict):
    status: Literal["found", "empty", "invalid"]
    category: str | None
    applied: dict[str, dict[str, Any]]
    count: int | None
    errors: list[dict[str, Any]]


class OptionDict(TypedDict):
    key: str
    label: str
    type: str
    unit: str | None
    values: list[ValueCountDict]
    range: RangeDict | None


class OptionsResult(TypedDict):
    status: Literal["ok", "empty", "invalid"]
    category: str | None
    applied: dict[str, dict[str, Any]]
    count: int | None
    options: list[OptionDict]
    errors: list[dict[str, Any]]


class ProductsResult(TypedDict):
    status: Literal["found", "not_found", "invalid"]
    category: str | None
    applied: dict[str, dict[str, Any]]
    count: int | None
    ids: list[int]
    truncated: bool | None
    errors: list[dict[str, Any]]
