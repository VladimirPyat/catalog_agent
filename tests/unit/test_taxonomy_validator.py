"""Валидатор фильтров таксономии на маленькой таксономии (enum, num, bool)."""

from __future__ import annotations

from typing import Any

import pytest

from catalog.taxonomy import Taxonomy, validate_filters

SCALAR_OPS = ["$eq", "$in"]
NUM_OPS = ["$eq", "$in", "$gte", "$lte"]

TAX = Taxonomy.model_validate(
    {
        "version": 1,
        "source": "1sm_price.xlsx",
        "price_list_date": "2026-10-06",
        "categories": [
            {
                "slug": "gpu",
                "label": "Видеокарты",
                "slug_alt": [],
                "product_count": 10,
                "attributes": [
                    {
                        "key": "gpu_model", "label": "Видеочип", "key_alt": [], "type": "enum",
                        "unit": None, "applies_when": None, "ops": SCALAR_OPS,
                        "values": [{"value": "RTX 5060 Ti", "count": 6}, {"value": "GT 210", "count": 4}],
                    },
                    {
                        "key": "vram", "label": "Память", "key_alt": [], "type": "num", "unit": "GB",
                        "applies_when": None, "ops": NUM_OPS, "range": {"min": 1, "max": 16},
                        "values": [{"value": 1, "count": 4}, {"value": 8, "count": 5}, {"value": 16, "count": 1}],
                    },
                    {
                        "key": "lhr", "label": "LHR", "key_alt": [], "type": "bool", "unit": None,
                        "applies_when": None, "ops": SCALAR_OPS,
                        "values": [{"value": True, "count": 3}, {"value": False, "count": 7}],
                    },
                ],
                "card_attributes": [{"key": "bus_width", "label": "Шина", "unit": "bit"}],
            }
        ],
    }
)
AGENT_KEYS = ["gpu_model", "vram", "lhr"]


def _reasons(category: Any, filters: Any) -> list[tuple[str, str]]:
    result = validate_filters(TAX, category, filters)
    assert not result.ok
    return [(e.field, e.reason) for e in result.errors]


def test_valid_filters_normalised() -> None:
    """[VAL-1]"""
    result = validate_filters(
        TAX, "gpu", {"gpu_model": {"$eq": "  rtx   5060 ti "}, "vram": {"$in": [8, 16]}, "lhr": {"$eq": "true"}}
    )
    assert result.ok and not result.errors
    assert result.filters == {
        "gpu_model": {"$eq": "RTX 5060 Ti"},
        "vram": {"$in": [8.0, 16.0]},
        "lhr": {"$eq": True},
    }
    assert isinstance(result.filters["vram"]["$in"][0], float)


def test_unknown_category_and_key() -> None:
    """[VAL-2]"""
    result = validate_filters(TAX, "psu", {})
    assert [(e.field, e.reason, e.allowed) for e in result.errors] == [("category", "unknown_category", ["gpu"])]
    result = validate_filters(TAX, "gpu", {"bus_width": {"$eq": 128}, "color": {"$eq": "red"}})
    assert [(e.field, e.reason) for e in result.errors] == [("bus_width", "unknown_key"), ("color", "unknown_key")]
    assert all(e.allowed == AGENT_KEYS for e in result.errors)


@pytest.mark.parametrize(
    ("filters", "allowed"),
    [
        ({"gpu_model": {"$gte": "RTX"}}, SCALAR_OPS),
        ({"vram": {"$like": 8}}, NUM_OPS),
        ({"lhr": {"$lte": True}}, SCALAR_OPS),
    ],
)
def test_bad_op(filters: dict[str, Any], allowed: list[str]) -> None:
    """[VAL-3] allowed = `ops` атрибута (S1)."""
    result = validate_filters(TAX, "gpu", filters)
    assert [(e.reason, e.allowed) for e in result.errors] == [("bad_op", allowed)]


@pytest.mark.parametrize(
    "filters",
    [
        {"vram": {"$eq": "8"}},
        {"vram": {"$eq": True}},
        {"gpu_model": {"$eq": ["GT 210"]}},
        {"gpu_model": {"$in": "GT 210"}},
        {"gpu_model": {"$in": []}},
        {"gpu_model": "GT 210"},
    ],
)
def test_bad_type(filters: dict[str, Any]) -> None:
    """[VAL-4]"""
    assert [r for _, r in _reasons("gpu", filters)] == ["bad_type"]


def test_unknown_value() -> None:
    """[VAL-5] enum вне списка, num $eq/$in вне списка; $gte/$lte — любое число."""
    result = validate_filters(TAX, "gpu", {"gpu_model": {"$eq": "RTX 9999"}})
    assert [(e.reason, e.allowed) for e in result.errors] == [("unknown_value", ["RTX 5060 Ti", "GT 210"])]
    assert _reasons("gpu", {"vram": {"$eq": 3}}) == [("vram", "unknown_value")]
    assert _reasons("gpu", {"vram": {"$in": [8, 3]}}) == [("vram", "unknown_value")]
    for op in ("$gte", "$lte"):
        result = validate_filters(TAX, "gpu", {"vram": {op: 3}})
        assert result.ok and result.filters == {"vram": {op: 3.0}}


def test_several_errors_and_several_ops() -> None:
    """[VAL-6]"""
    reasons = _reasons("gpu", {"gpu_model": {"$eq": "X"}, "vram": {"$like": 1}, "color": {"$eq": "red"}})
    assert sorted(reasons) == [("color", "unknown_key"), ("gpu_model", "unknown_value"), ("vram", "bad_op")]
    result = validate_filters(TAX, "gpu", {"vram": {"$gte": 8, "$lte": 16}})
    assert result.ok and result.filters == {"vram": {"$gte": 8.0, "$lte": 16.0}}


@pytest.mark.parametrize(
    ("category", "filters"),
    [
        ("gpu", None),
        ("gpu", ["vram"]),
        ("gpu", {"vram": None}),
        ("gpu", {"vram": {"$eq": {"a": 1}}}),
        ("gpu", {1: {"$eq": 1}}),
        (None, {}),
        (["gpu"], {}),
    ],
)
def test_never_raises(category: Any, filters: Any) -> None:
    """[VAL-7]"""
    result = validate_filters(TAX, category, filters)
    assert not result.ok and result.errors
