"""[S4-TICKET/capacity-tolerance] Storage capacity: 1000 ≈ 1024, 500 ≈ 512 … on the real-price-list DB."""

from __future__ import annotations

from typing import Any

import pytest

from catalog.equivalents import equivalent_numbers
from catalog.tools import ToolContext, run_tool


def _products(ctx: ToolContext, filters: dict[str, Any]) -> dict[str, Any]:
    return run_tool("get_products", {"category": "storage", "filters": filters}, ctx)


def _search(ctx: ToolContext, filters: dict[str, Any]) -> dict[str, Any]:
    return run_tool("search_with_filters", {"category": "storage", "filters": filters}, ctx)


@pytest.mark.parametrize(("decimal", "binary"), [(1000, 1024), (2000, 2048), (500, 512), (250, 256), (4000, 4096)])
def test_capacity_eq_binary_matches_decimal(ctx: ToolContext, decimal: int, binary: int) -> None:
    by_decimal = _products(ctx, {"capacity": {"$eq": decimal}})
    by_binary = _products(ctx, {"capacity": {"$eq": binary}})
    assert by_decimal["status"] == "found"
    assert by_binary["status"] == "found"
    assert sorted(by_binary["ids"]) == sorted(by_decimal["ids"])
    assert by_binary["count"] == by_decimal["count"]


def test_capacity_1024_applied_kept_as_sent(ctx: ToolContext) -> None:
    result = _search(ctx, {"capacity": {"$eq": 1024}})
    assert result["status"] == "found"
    assert result["applied"] == {"capacity": {"$eq": 1024}}
    assert result["count"] == _search(ctx, {"capacity": {"$eq": 1000}})["count"]


def test_capacity_in_widened(ctx: ToolContext) -> None:
    by_in = _products(ctx, {"capacity": {"$in": [1024, 2048]}})
    by_eq = _products(ctx, {"capacity": {"$in": [1000, 2000]}})
    assert by_in["status"] == "found"
    assert sorted(by_in["ids"]) == sorted(by_eq["ids"])


def test_capacity_unlisted_values_not_widened(ctx: ToolContext) -> None:
    """240 and 256 are different SKUs; 240 is not in the equivalence table."""
    only_240 = _search(ctx, {"capacity": {"$eq": 240}})
    with_256 = _search(ctx, {"capacity": {"$in": [240, 256]}})
    assert only_240["status"] == "found"
    assert with_256["count"] > only_240["count"]


def test_equivalents_table_scope() -> None:
    assert equivalent_numbers("storage", "capacity", 1024) == [1024.0, 1000.0]
    assert equivalent_numbers("storage", "capacity", 1000) == [1000.0, 1024.0]
    assert equivalent_numbers("storage", "capacity", 240) == [240.0]
    assert equivalent_numbers("ram", "capacity", 1024) == [1024.0]
    assert equivalent_numbers("storage", "price", 1000) == [1000.0]
