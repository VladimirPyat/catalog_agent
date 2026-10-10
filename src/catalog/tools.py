"""Диспетчер инструментов каталога и их JSON-схемы для function calling (контракт `tools_api`).

`run_tool` не бросает исключений на плохой ввод модели (неизвестный инструмент, битый JSON,
неверные аргументы, ошибки фильтров) — всё возвращается как `status: invalid`; ошибки БД
пробрасываются.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session

from catalog import executor
from catalog.query import PRICE_KEY
from catalog.schemas import FiltersByCategoryArgs, OptionsArgs, ProductsArgs, SearchArgs, ToolError
from catalog.taxonomy import TaxAttribute, TaxCategory, Taxonomy

FILTERS_BY_CATEGORY = "filters_by_category"
SEARCH_WITH_FILTERS = "search_with_filters"
GET_OPTIONS = "get_options"
GET_PRODUCTS = "get_products"


@dataclass
class ToolContext:
    """Фабрика сессий БД и текущая таксономия (`refresh_filters`)."""

    session_factory: Callable[[], Session]
    taxonomy: Taxonomy


@dataclass(frozen=True)
class _Tool:
    args_model: type[BaseModel]
    run: Callable[[Session, Taxonomy, Any], Mapping[str, Any]]
    invalid: Callable[[Any, list[dict[str, Any]]], Mapping[str, Any]]
    description: str


_TOOLS: dict[str, _Tool] = {
    FILTERS_BY_CATEGORY: _Tool(
        FiltersByCategoryArgs,
        executor.filters_by_category,
        executor.invalid_filters_by_category,
        "List the filters of a catalog category with allowed values and product counts.",
    ),
    SEARCH_WITH_FILTERS: _Tool(
        SearchArgs,
        executor.search_with_filters,
        executor.invalid_search,
        "Match filters and return applied filters plus count; the agent runtime adds too_many/within_limit booleans.",
    ),
    GET_OPTIONS: _Tool(
        OptionsArgs,
        executor.get_options,
        executor.invalid_options,
        "Show values with product counts for filter keys within the current filters.",
    ),
    GET_PRODUCTS: _Tool(
        ProductsArgs,
        executor.get_products,
        executor.invalid_products,
        "Return ids of products matching the filters: in stock first, then by price.",
    ),
}


def _error(error: ToolError) -> list[dict[str, Any]]:
    return [error.model_dump()]


def _bad_args(model: type[BaseModel], exc: ValidationError) -> list[dict[str, Any]]:
    errors: list[dict[str, Any]] = []
    for item in exc.errors():
        field = ".".join(str(part) for part in item["loc"]) or "args"
        allowed = list(model.model_fields) if item["type"] == "extra_forbidden" else []
        errors.append(ToolError(field=field, reason="bad_arg", allowed=allowed).model_dump())
    return errors


def run_tool(name: Any, args: Any, ctx: ToolContext) -> dict[str, Any]:
    """Выполняет инструмент `name` с аргументами (dict или JSON-строка); результат JSON-совместим."""
    tool = _TOOLS.get(name) if isinstance(name, str) else None
    if tool is None:
        return {
            "status": "invalid",
            "errors": _error(ToolError(field="name", reason="unknown_tool", allowed=list(_TOOLS))),
        }

    payload: Any = args
    if isinstance(args, str | bytes):
        try:
            payload = json.loads(args)
        except ValueError:
            return dict(tool.invalid(None, _error(ToolError(field="args", reason="bad_json"))))
        if not isinstance(payload, dict):
            return dict(tool.invalid(None, _error(ToolError(field="args", reason="bad_json"))))
    if not isinstance(payload, dict):
        return dict(tool.invalid(None, _error(ToolError(field="args", reason="bad_arg"))))

    category = payload.get("category")
    try:
        parsed = tool.args_model.model_validate(payload)
    except ValidationError as exc:
        return dict(tool.invalid(category if isinstance(category, str) else None, _bad_args(tool.args_model, exc)))

    with ctx.session_factory() as session:
        return dict(tool.run(session, ctx.taxonomy, parsed))


def _describe(attr: TaxAttribute) -> str:
    return f"{attr.label}, {attr.unit}" if attr.unit else attr.label


def _value_schema(attr: TaxAttribute) -> dict[str, Any]:
    if attr.type == "bool":
        return {"type": "boolean"}
    values = [v.value for v in attr.values]
    kind = "number" if attr.type == "num" else "string"
    return {"type": kind, "enum": values} if values else {"type": kind}


def _filter_schema(attr: TaxAttribute) -> dict[str, Any]:
    properties: dict[str, Any] = {}
    for op in attr.ops:
        if op == "$eq":
            properties[op] = _value_schema(attr)
        elif op == "$in":
            properties[op] = {"type": "array", "items": _value_schema(attr), "minItems": 1}
        else:
            bound: dict[str, Any] = {"type": "number"}
            if attr.key == PRICE_KEY:
                bound["minimum"] = 0
            properties[op] = bound
    return {
        "type": "object",
        "description": _describe(attr),
        "properties": properties,
        "additionalProperties": False,
        "minProperties": 1,
    }


def _function(name: str, properties: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": _TOOLS[name].description,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": ["category"],
                "additionalProperties": False,
            },
        },
    }


def _category_tools(cat: TaxCategory) -> list[dict[str, Any]]:
    keys = [a.key for a in cat.attributes]
    base: dict[str, Any] = {
        "category": {"const": cat.slug},
        "filters": {
            "type": "object",
            "description": "Filters as {key: {op: value}}; {} means the whole category.",
            "properties": {a.key: _filter_schema(a) for a in cat.attributes},
            "additionalProperties": False,
        },
    }
    keys_schema = {
        "type": "array",
        "description": "Filter keys to show values for; default: keys not filtered yet, except price.",
        "items": {"type": "string", "enum": keys},
    }
    limit_schema: dict[str, Any] = {
        "type": "integer",
        "minimum": 1,
        "description": "Maximum number of ids; omit for all.",
    }
    return [
        _function(SEARCH_WITH_FILTERS, dict(base)),
        _function(GET_OPTIONS, {**base, "keys": keys_schema}),
        _function(GET_PRODUCTS, {**base, "limit": limit_schema}),
    ]


def tool_schemas(
    tax: Taxonomy,
    category: str | None = None,
    *,
    max_ids: int | None = None,
) -> list[dict[str, Any]]:
    """Схемы инструментов в формате OpenAI: без категории — `filters_by_category`, с категорией — три
    инструмента поиска с фильтрами этой категории. Неизвестная категория — `ValueError`.

    `max_ids` — верхняя граница `limit` в схеме `get_products` (порог агента из `config/agent.yaml`).
    """
    if category is None:
        slugs = [c.slug for c in tax.categories]
        return [_function(FILTERS_BY_CATEGORY, {"category": {"type": "string", "enum": slugs}})]
    cat = tax.category(category)
    if cat is None:
        raise ValueError(f"unknown category {category!r}")
    schemas = _category_tools(cat)
    if max_ids is not None:
        for item in schemas:
            fn = item.get("function") or {}
            if fn.get("name") != GET_PRODUCTS:
                continue
            props = (fn.get("parameters") or {}).get("properties") or {}
            limit_schema = props.get("limit")
            if isinstance(limit_schema, dict):
                limit_schema["maximum"] = max_ids
    return schemas
