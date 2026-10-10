"""`tool_schemas`: форма OpenAI function calling и согласованность со схемой валидатора.

Таксономия — `refresh_filters` по временной БД с реальными CSV (как в `tests/integration`).
Пакета `jsonschema` нет: структура проверяется напрямую мини-проверкой `_conforms`.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy.orm import Session
from tests.integration.catalog_testlib import SLUGS, category_yaml, imported_engine

from catalog.filters import refresh_filters
from catalog.taxonomy import Taxonomy, validate_filters
from catalog.tools import tool_schemas

TOOLS = ["search_with_filters", "get_options", "get_products"]
TYPE_CHECKS = {
    "object": lambda v: isinstance(v, dict),
    "array": lambda v: isinstance(v, list),
    "string": lambda v: isinstance(v, str),
    "number": lambda v: isinstance(v, int | float) and not isinstance(v, bool),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "boolean": lambda v: isinstance(v, bool),
}


@pytest.fixture(scope="module")
def tax(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Taxonomy]:
    engine = imported_engine(Path(tmp_path_factory.mktemp("db")) / "catalog.db")
    with Session(engine) as s:
        yield refresh_filters(s)
    engine.dispose()


def _conforms(schema: dict[str, Any], value: Any) -> bool:
    """Подмножество JSON Schema, которое использует `tool_schemas`."""
    kind = schema.get("type")
    if kind is not None and not TYPE_CHECKS[kind](value):
        return False
    if "const" in schema and value != schema["const"]:
        return False
    if "enum" in schema and value not in schema["enum"]:
        return False
    if "minimum" in schema and value < schema["minimum"]:
        return False
    if kind == "array":
        if len(value) < schema.get("minItems", 0):
            return False
        return all(_conforms(schema.get("items", {}), item) for item in value)
    if kind == "object":
        props = schema.get("properties", {})
        if any(r not in value for r in schema.get("required", [])):
            return False
        if len(value) < schema.get("minProperties", 0):
            return False
        for key, item in value.items():
            if key in props:
                if not _conforms(props[key], item):
                    return False
            elif schema.get("additionalProperties", True) is False:
                return False
    return True


def _by_name(schemas: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {s["function"]["name"]: s for s in schemas}


def _filters_schema(tax: Taxonomy, slug: str, tool: str = "search_with_filters") -> dict[str, Any]:
    schema: dict[str, Any] = _by_name(tool_schemas(tax, slug))[tool]["function"]["parameters"]["properties"]["filters"]
    return schema


def test_without_category(tax: Taxonomy) -> None:
    """[TS-1] одна функция `filters_by_category`, enum категорий = 5 slug; форма OpenAI."""
    schemas = tool_schemas(tax)
    assert len(schemas) == 1
    tool = schemas[0]
    assert tool["type"] == "function" and set(tool) == {"type", "function"}
    fn = tool["function"]
    assert set(fn) == {"name", "description", "parameters"}
    assert fn["name"] == "filters_by_category"
    assert isinstance(fn["description"], str) and fn["description"]
    params = fn["parameters"]
    assert params["type"] == "object"
    assert params["properties"]["category"]["enum"] == list(SLUGS)
    assert params["required"] == ["category"]
    assert params.get("additionalProperties") is False
    assert _conforms(params, {"category": "gpu"}) and not _conforms(params, {"category": "psu"})


def test_gpu_category_tools(tax: Taxonomy) -> None:
    """[TS-2] 3 функции; ключи фильтров = агентские ключи gpu + price; additionalProperties false; enum; price."""
    schemas = tool_schemas(tax, "gpu")
    assert [s["function"]["name"] for s in schemas] == TOOLS
    gpu = tax.category("gpu")
    assert gpu is not None
    gpu_model = gpu.attribute("gpu_model")
    assert gpu_model is not None
    yaml_keys = [a["key"] for a in category_yaml("gpu")["attributes"] if a["agent_filterable"]]
    for schema in schemas:
        assert schema["type"] == "function"
        params = schema["function"]["parameters"]
        assert params["type"] == "object" and params["additionalProperties"] is False
        assert "category" in params["required"]
        filters = params["properties"]["filters"]
        assert list(filters["properties"]) == [*yaml_keys, "price"]
        assert filters["additionalProperties"] is False
        for key, op_schema in filters["properties"].items():
            attr = gpu.attribute(key)
            assert attr is not None
            assert op_schema["type"] == "object" and op_schema["additionalProperties"] is False, key
            assert list(op_schema["properties"]) == list(attr.ops), key
        model = filters["properties"]["gpu_model"]["properties"]
        assert model["$eq"] == {"type": "string", "enum": [v.value for v in gpu_model.values]}
        assert model["$in"]["type"] == "array" and model["$in"]["minItems"] == 1
        assert model["$in"]["items"] == model["$eq"]
        price = filters["properties"]["price"]["properties"]
        assert set(price) == {"$gte", "$lte"}
        assert all(p == {"type": "number", "minimum": 0} for p in price.values())
    names = _by_name(schemas)
    keys = names["get_options"]["function"]["parameters"]["properties"]["keys"]
    assert keys["type"] == "array" and keys["items"]["enum"] == [a.key for a in gpu.attributes]
    limit = names["get_products"]["function"]["parameters"]["properties"]["limit"]
    assert limit["type"] == "integer" and limit["minimum"] == 1
    assert "keys" not in names["search_with_filters"]["function"]["parameters"]["properties"]
    assert "limit" not in names["get_options"]["function"]["parameters"]["properties"]


def test_bool_attribute(tax: Taxonomy) -> None:
    """[TS-2] bool (cpu `integrated_graphics`) → `{"type": "boolean"}`; num → number + enum значений."""
    props = _filters_schema(tax, "cpu")["properties"]
    assert props["integrated_graphics"]["properties"]["$eq"] == {"type": "boolean"}
    assert props["integrated_graphics"]["properties"]["$in"]["items"] == {"type": "boolean"}
    cores = props["cores"]["properties"]
    cpu = tax.category("cpu")
    attr = cpu.attribute("cores") if cpu is not None else None
    assert attr is not None
    assert cores["$eq"] == {"type": "number", "enum": [v.value for v in attr.values]}
    assert cores["$gte"] == {"type": "number"} and cores["$lte"] == {"type": "number"}


@pytest.mark.parametrize("slug", SLUGS)
def test_schema_consistent_with_validator(tax: Taxonomy, slug: str) -> None:
    """[TS-3] аргументы, проходящие схему, проходят валидатор; чужой ключ/операцию отвергают оба."""
    cat = tax.category(slug)
    assert cat is not None
    params = _by_name(tool_schemas(tax, slug))["search_with_filters"]["function"]["parameters"]
    filters_schema = params["properties"]["filters"]

    combined: dict[str, Any] = {}
    for attr in cat.attributes:
        op_schema = filters_schema["properties"][attr.key]
        if attr.values:
            first = attr.values[0].value
            per_op = {"$eq": first, "$in": [first], "$gte": first, "$lte": first}
        else:
            per_op = {"$gte": 0, "$lte": 1_000_000}
        for op in attr.ops:
            single = {attr.key: {op: per_op[op]}}
            assert _conforms(params, {"category": slug, "filters": single}), single
            assert validate_filters(tax, slug, single).ok, single
        for op in {"$eq", "$in", "$gte", "$lte"} - set(attr.ops):
            single = {attr.key: {op: per_op.get(op, 1)}}
            assert not _conforms(op_schema, single[attr.key]), single
            assert not validate_filters(tax, slug, single).ok, single
        combined[attr.key] = {"$eq": attr.values[0].value} if attr.values else {"$lte": 1_000_000}
    assert _conforms(params, {"category": slug, "filters": combined})
    assert validate_filters(tax, slug, combined).ok

    foreign = {"definitely_not_a_key": {"$eq": "x"}}
    assert not _conforms(params, {"category": slug, "filters": foreign})
    assert not validate_filters(tax, slug, foreign).ok
    for card in cat.card_attributes:
        assert card.key not in filters_schema["properties"]
        assert not validate_filters(tax, slug, {card.key: {"$eq": 1}}).ok
    assert _conforms(params, {"category": slug, "filters": {}})
    assert validate_filters(tax, slug, {}).ok


def test_unknown_category_and_json(tax: Taxonomy) -> None:
    """[TS-4] неизвестная категория → ValueError; все схемы сериализуются в JSON."""
    with pytest.raises(ValueError):
        tool_schemas(tax, "tv")
    json.dumps(tool_schemas(tax), ensure_ascii=False)
    for slug in SLUGS:
        json.dumps(tool_schemas(tax, slug), ensure_ascii=False)
